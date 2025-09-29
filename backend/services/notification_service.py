# backend/services/notification_service.py
import os
import json
import asyncio
import logging
import redis
from threading import Lock

logger = logging.getLogger(__name__)

class NotificationService:
    def __init__(self):
        self.REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self.CHANNEL = "notifications"
        self.clients = {}  # dict[session_id_str: list[WebSocket]]
        self.running = False
        self.client = None
        self.pubsub = None
        self.latest_logs = []  # Global storage for filtered logs
        self._logs_lock = Lock()  # Thread-safe lock for updating latest_logs

    async def start(self):
        """Start the notification service and Redis listener."""
        logger.info("Starting notification service...")
        try:
            self.client = redis.Redis.from_url(self.REDIS_URL, decode_responses=True)
            self.pubsub = self.client.pubsub()
            self.pubsub.subscribe(self.CHANNEL)
            self.running = True
            asyncio.create_task(self._listen_redis())
            logger.info("Notification service started successfully.")
        except Exception as e:
            logger.error(f"Failed to start notification service: {e}")
            self.running = False

    async def stop(self):
        """Stop the notification service and Redis listener."""
        logger.info("Stopping notification service...")
        self.running = False
        if self.pubsub:
            self.pubsub.unsubscribe()
        if self.client:
            self.client.close()
        self.clients.clear()
        with self._logs_lock:
            self.latest_logs = []
        logger.info("Notification service stopped.")

    async def _listen_redis(self):
        """Listen for Redis messages asynchronously."""
        try:
            logger.debug("Starting async Redis listener loop")
            while self.running:
                message = self.pubsub.get_message(timeout=1.0)
                if message is None:
                    await asyncio.sleep(0.1)  # Small delay to prevent busy waiting
                    continue
                
                logger.debug("Received Redis message: %s", message)
                if message["type"] == "message":
                    try:
                        data = json.loads(message["data"])
                        logger.info("Processing message: %s", data)
                        # Check for logs type and filter violations
                        if data.get("type") == "logs" and "violations" in data:
                            filtered_logs = [
                                {
                                    "type": violation.get("type"),
                                    "summary": violation.get("summary"),
                                    "details": violation.get("details") or violation.get("asShortString") or ""
                                }
                                for violation in data["violations"]
                                if violation.get("type") and violation.get("summary")  # Only require type and summary
                            ]
                            with self._logs_lock:
                                self.latest_logs = filtered_logs
                            logger.info(f"Updated latest_logs with {len(filtered_logs)} violations")
                            logger.info(f"Updated latest_logs with {len(filtered_logs)} violations")
                        await self.broadcast(data)
                    except json.JSONDecodeError as e:
                        logger.warning("Failed to parse JSON: %s", e)
                        data = {"raw": message["data"]}
                        await self.broadcast(data)
                    
        except Exception as e:
            logger.error("❌ Error in Redis listener: %s", e)
            self.running = False

    async def _send_to_session(self, session_id: str, data: dict):
        """Helper method to send data to a specific session."""
        if session_id not in self.clients:
            return
            
        disconnected = []
        for ws in self.clients[session_id]:
            try:
                await ws.send_json(data)
                logger.info(f"Sent to session {session_id}: {data}")
            except Exception as e:
                logger.error(f"Error sending to session {session_id}: {e}")
                disconnected.append(ws)
        
        for ws in disconnected:
            await self.disconnect(ws, session_id)

    async def connect(self, websocket: 'WebSocket', session_id: str, db: 'Session'):
        """Register a WebSocket connection for a session."""
        if session_id not in self.clients:
            self.clients[session_id] = []
        self.clients[session_id].append(websocket)
        logger.info(f"WebSocket connected for session: {session_id}. Total connections: {len(self.clients[session_id])}")

    async def disconnect(self, websocket: 'WebSocket', session_id: str):
        """Unregister a WebSocket connection for a session."""
        if session_id in self.clients:
            if websocket in self.clients[session_id]:
                self.clients[session_id].remove(websocket)
            if not self.clients[session_id]:
                del self.clients[session_id]
        logger.info(f"WebSocket disconnected for session: {session_id}. Remaining connections: {len(self.clients.get(session_id, []))}")

    async def broadcast(self, data: dict):
        """Broadcast message to all WebSockets or specific session."""
        session_id = data.get("session_id")
        
        if session_id:
            # Send to specific session
            session_id = str(session_id)
            if session_id in self.clients:
                await self._send_to_session(session_id, data)
            else:
                logger.warning(f"Session {session_id} not found in active clients")
        else:
            # Send to ALL sessions when no session_id specified
            logger.info(f"Broadcasting to all {len(self.clients)} sessions")
            for session_id in list(self.clients.keys()):
                await self._send_to_session(session_id, data)

    async def publish_notification(self, notification: 'Notification'):
        """Publish a notification to Redis."""
        try:
            data = notification.dict()
            self.client.publish(self.CHANNEL, json.dumps(data))
            logger.info(f"Notification published: {data}")
        except Exception as e:
            logger.error(f"Error publishing notification: {e}")

    def publish_raw(self, data: dict):
        """Publish raw data to Redis."""
        try:
            if self.client:
                self.client.publish(self.CHANNEL, json.dumps(data))
                logger.info(f"Raw data published: {data}")
            else:
                logger.error("Redis client not initialized")
        except Exception as e:
            logger.error(f"Error publishing raw data: {e}")

# Instantiate the service (assuming it's a singleton imported elsewhere)
notification_service = NotificationService()