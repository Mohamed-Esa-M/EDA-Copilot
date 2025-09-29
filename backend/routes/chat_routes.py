from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from backend.services.chat_service import ChatService, ensure_model_loaded
from backend.services.conversation_buffer_memory import ConversationBufferMemory
from backend.services.rag_processor import RAGProcessor
from backend.services.prompt_template import PromptTemplate
from backend.config.llm_config import llm_config
from backend.schemas.chat_schemas import (
    StartChatRequest,
    ChatResponse,
    SendMessageRequest,
    GetChatMessagesResponse,
    ConversationSummary,
    ShareChatResponse,
    SharedChatResponse
)
from backend.models.base import get_db
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from backend.services.auth_service import get_current_user, get_current_session
from uuid import uuid4, UUID
from typing import List
import logging
import json
import asyncio
import ollama
from datetime import datetime
import traceback
import queue
import threading

logger = logging.getLogger(__name__)

buffer_memory = ConversationBufferMemory()
rag_processor = RAGProcessor()

chat_router = APIRouter(
    prefix="/{session_id}/chat",
    tags=["chat"],
    responses={404: {"description": "Not found"}},
)

shared_chat_router = APIRouter(
    prefix="/chat",
    tags=["chat"],
    responses={404: {"description": "Not found"}},
)

async def save_assistant_message_async(
    db: Session,
    chat_id: UUID,
    user_id: UUID,
    session_id: UUID,
    full_message: str,
    message_order: int,
    metadata: ConversationMetadata,
    user_message_text: str,
):
    """Persist assistant reply + update metadata + buffer."""
    try:
        logger.info(f"Saving assistant message for chat_id: {chat_id}, order: {message_order}")
        assistant_msg = ConversationHistory(
            conversation_id=chat_id,
            user_id=user_id,
            session_id=session_id,
            message_text=full_message,
            message_role="assistant",
            message_order=message_order,
            write_status="written",
        )
        db.add(assistant_msg)

        metadata.message_count += 2
        metadata.total_tokens += len(user_message_text.split()) + len(full_message.split())
        metadata.updated_at = datetime.utcnow()
        db.commit()

        buffer_memory.update_buffer(str(chat_id), {"role": "assistant", "content": full_message})
        logger.info(f"Assistant message saved for chat_id: {chat_id}, order: {message_order}")
    except Exception as e:
        logger.error(f"Failed to save assistant message for chat_id {chat_id}: {str(e)}")
        logger.error(traceback.format_exc())
        raise

@chat_router.get("/models", response_model=List[dict])
async def get_available_models(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Fetching available models for session_id: {session_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")

        models_response = await asyncio.to_thread(ollama.list)
        model_list = []
        models_data = []

        if hasattr(models_response, "models") and models_response.models:
            models_data = models_response.models
        elif isinstance(models_response, dict) and "models" in models_response:
            models_data = models_response["models"]
        elif isinstance(models_response, list):
            models_data = models_response

        for model in models_data:
            if isinstance(model, dict):
                model_name = model.get("model", model.get("name", ""))
                size = model.get("size", 0)
            else:
                model_name = getattr(model, "model", getattr(model, "name", ""))
                size = getattr(model, "size", 0)

            if not model_name:
                continue

            size_info = f" ({round(size / (1024**3), 1)}GB)" if size else ""
            base_name = model_name.split(":")[0]
            model_list.append(
                {
                    "id": base_name,
                    "name": f"{base_name.replace('-', ' ').title()}{size_info}",
                    "provider": "ollama",
                    "requiresApi": False,
                    "full_name": model_name,
                }
            )

        logger.info(f"Retrieved {len(model_list)} models")
        return model_list
    except Exception as e:
        logger.error(f"Failed to fetch models from Ollama: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Failed to fetch models: {str(e)}")

@chat_router.get("/history", response_model=List[ConversationSummary])
async def list_chat_history(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Session ID: {session_id}")
        logger.info(f"DB Session: {db}")
        logger.info(f"User: {user}")
        logger.info(f"Session: {session}")
        logger.info(f"Getting chat history for user: {user.user_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        
        result = ChatService.list_chat_history(db, user)
        logger.info(f"Successfully retrieved {len(result)} chats")
        return result
        
    except Exception as e:
        logger.error(f"Error in list_chat_history: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@chat_router.post("", response_model=ChatResponse)
async def start_chat(
    session_id: UUID,
    request: StartChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Starting new chat for session_id: {session_id}, user: {user.user_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")

        metadata = await ChatService.create_chat(db, session_id, user, request.dict(exclude_unset=True))
        logger.info(f"Created chat with metadata_id: {metadata.metadata_id}")
        return ChatResponse(
            chat_id=metadata.metadata_id,
            session_id=session_id,
            title=metadata.title,
            created_at=metadata.created_at,
        )
    except Exception as e:
        logger.error(f"Error starting chat: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

# @chat_router.post("/{chat_id}", response_model=None)
# async def send_message(
#     session_id: UUID,
#     chat_id: UUID,
#     request: SendMessageRequest,
#     db: Session = Depends(get_db),
#     user: User = Depends(get_current_user),
#     session: DBSession = Depends(get_current_session),
#     request_context: Request = None,
# ):
#     try:
#         logger.info(f"=== STREAM RESPONSE STARTED for chat_id: {chat_id}, session_id: {session_id}, user: {user.user_id} ===")
#         if session.session_id != session_id:
#             raise HTTPException(status_code=403, detail="Session ID mismatch")

#         user_id = user.user_id

#         async def stream_response():
#             try:
#                 yield f"data: {json.dumps({'debug': 'Stream response started'})}\n\n"

#                 def get_metadata_sync():
#                     try:
#                         logger.info(f"Fetching metadata for chat_id: {chat_id}, user_id: {user_id}")
#                         metadata = db.query(ConversationMetadata).filter(
#                             ConversationMetadata.metadata_id == chat_id,
#                             ConversationMetadata.user_id == user_id,
#                         ).first()
#                         logger.info(f"Metadata found: {metadata is not None}")
#                         return metadata
#                     except Exception as e:
#                         logger.error(f"Error fetching metadata: {str(e)}")
#                         raise

#                 metadata = await asyncio.to_thread(get_metadata_sync)
#                 if not metadata:
#                     logger.error(f"Chat not found for chat_id: {chat_id}")
#                     yield f"data: {json.dumps({'error': 'Chat not found'})}\n\n"
#                     return

#                 if getattr(request, "model_name", None):
#                     model_name = request.model_name
#                 else:
#                     model_name = f"{getattr(llm_config, 'DEFAULT_MODEL_NAME', 'llama3')}:{getattr(llm_config, 'MODEL_SIZE', 'latest')}"

#                 try:
#                     logger.info(f"Ensuring model is loaded: {model_name}")
#                     model_name = await asyncio.wait_for(ensure_model_loaded(model_name), timeout=10.0)
#                     logger.info(f"Model loaded successfully: {model_name}")
#                 except asyncio.TimeoutError:
#                     logger.warning(f"Timeout loading model {model_name}. Assuming model exists.")
#                     model_name = "gpt-oss:20b"
#                 except Exception as e:
#                     logger.error(f"Model load failed: {str(e)}")
#                     yield f"data: {json.dumps({'error': f'Model load failed: {str(e)}'})}\n\n"
#                     return

#                 try:
#                     logger.info(f"Testing model availability: {model_name}")
#                     test_response = await asyncio.to_thread(lambda: ollama.generate(model=model_name, prompt="test", stream=False))
#                     logger.info(f"Model test successful: {test_response.get('response', 'No response')}")
#                 except Exception as e:
#                     logger.error(f"Model test failed: {str(e)}")
#                     yield f"data: {json.dumps({'error': f'Model test failed: {str(e)}'})}\n\n"
#                     return

#                 history = buffer_memory.get_current_chat_context(str(chat_id))
#                 next_order = len(history) + 1
#                 logger.info(f"Retrieved history with {len(history)} messages, next_order: {next_order}")

#                 user_msg = ConversationHistory(
#                     conversation_id=chat_id,
#                     user_id=user_id,
#                     session_id=session_id,
#                     message_text=request.message_text,
#                     message_role="user",
#                     message_order=next_order,
#                     write_status="written",
#                 )
                
#                 def save_user_msg_sync():
#                     try:
#                         logger.info(f"Saving user message for chat_id: {chat_id}")
#                         db.add(user_msg)
#                         db.commit()
#                     except Exception as e:
#                         logger.error(f"Error saving user message: {str(e)}")
#                         raise
                
#                 await asyncio.to_thread(save_user_msg_sync)
#                 logger.info(f"User message saved for chat_id: {chat_id}")

#                 buffer_memory.update_buffer(str(chat_id), {"role": "user", "content": request.message_text})

#                 full_prompt = request.message_text
#                 try:
#                     logger.info("Starting RAG processing")
#                     rag_task = asyncio.create_task(
#                         rag_processor.query_unified_rag(
#                             request.message_text, getattr(request, "rag_data", None), model_name=model_name
#                         )
#                     )
#                     rag_context = await asyncio.wait_for(rag_task, timeout=2.0)
#                     full_prompt = PromptTemplate.create_unified_prompt(rag_context, request.message_text)
#                     logger.info("RAG processing completed")
#                 except Exception as e:
#                     logger.warning(f"RAG processing failed: {str(e)}")
#                     pass

#                 conversation_messages = []
#                 for msg in buffer_memory.get_current_chat_context(str(chat_id)):
#                     role = msg.get("role") or msg.get("message_role") or "user"
#                     content = msg.get("content") or msg.get("message_text") or ""
#                     conversation_messages.append({"role": role, "content": content})

#                 conversation_messages.append({"role": "user", "content": full_prompt})


#                 async def async_ollama_stream():
#                     q = queue.Queue()

#                     def producer():
#                         try:
#                             logger.info(f"Starting ollama.chat with model: {model_name}")
#                             response = ollama.chat(
#                                 model=model_name,
#                                 messages=conversation_messages,
#                                 options=getattr(llm_config, "LLM_OPTIONS", {}),
#                                 stream=True,
#                                 think = False
#                             )
#                             logger.info(f"Ollama.chat returned iterator: {type(response)}")
#                             for chunk in response:
#                                 logger.debug(f"Produced chunk: {chunk}")
#                                 q.put(chunk)
#                             q.put(None)
#                         except Exception as e:
#                             logger.error(f"Ollama producer error: {str(e)}")
#                             q.put(e)

#                     thread = threading.Thread(target=producer)
#                     thread.start()

#                     loop = asyncio.get_running_loop()
#                     while True:
#                         try:
#                             chunk = await loop.run_in_executor(None, lambda: q.get(timeout=10))
#                             if chunk is None:
#                                 logger.info("Ollama stream completed")
#                                 break
#                             if isinstance(chunk, Exception):
#                                 logger.error(f"Error in stream chunk: {str(chunk)}")
#                                 raise chunk
#                             yield chunk
#                         except queue.Empty:
#                             logger.error("Ollama stream timed out waiting for chunks")
#                             raise HTTPException(status_code=500, detail="Ollama stream timed out")
#                         except Exception as e:
#                             logger.error(f"Error in async_ollama_stream: {str(e)}")
#                             raise

#                     thread.join()

#                 message_id = str(uuid4())
#                 full_message = ""
#                 chunk_buffer = ""
#                 chunk_count = 0

#                 BATCH_CHUNKS = 8
#                 BATCH_CHARS = 200

#                 try:
#                     async for chunk in async_ollama_stream():
#                         content = chunk.get("message", {}).get("content", "")
#                         if content:
#                             full_message += content
#                             chunk_buffer += content
#                             chunk_count += 1
#                             logger.debug(f"Processed chunk {chunk_count}: {content}")

#                             if chunk_count >= BATCH_CHUNKS or len(chunk_buffer) >= BATCH_CHARS:
#                                 json_data = await asyncio.to_thread(json.dumps, {
#                                     "message_id": message_id,
#                                     "message_text": chunk_buffer,
#                                     "message_role": "assistant",
#                                 })
#                                 yield f"data: {json_data}\n\n"
#                                 chunk_buffer, chunk_count = "", 0
#                 except asyncio.CancelledError:
#                     logger.info(f"Stream cancelled by user for chat_id: {chat_id}")
#                     # Save partial response before stopping
#                     if full_message.strip():
#                         asyncio.create_task(
#                             save_assistant_message_async(
#                                 db, chat_id, user_id, session_id, full_message, next_order + 1, metadata, request.message_text
#                             )
#                         )
#                     yield f"data: {json.dumps({'stopped': True, 'message': 'Response stopped by user'})}\n\n"
#                     return

#                 if chunk_buffer:
#                     json_data = await asyncio.to_thread(json.dumps, {
#                         "message_id": message_id,
#                         "message_text": chunk_buffer,
#                         "message_role": "assistant",
#                     })
#                     yield f"data: {json_data}\n\n"
#                     logger.info(f"Flushed residual chunk for message_id: {message_id}")

#                 asyncio.create_task(
#                     save_assistant_message_async(
#                         db, chat_id, user_id, session_id, full_message, next_order + 1, metadata, request.message_text
#                     )
#                 )

#                 yield "data: [DONE]\n\n"
#                 logger.info(f"Stream response completed for chat_id: {chat_id}")

#             except Exception as e:
#                 logger.error(f"Error in stream_response: {str(e)}")
#                 logger.error(traceback.format_exc())
#                 json_data = await asyncio.to_thread(json.dumps, {'error': {'message': str(e), 'type': type(e).__name__}})
#                 yield f"data: {json_data}\n\n"

#         headers = {
#             "Cache-Control": "no-cache, no-transform",
#             "Connection": "keep-alive",
#             "X-Accel-Buffering": "no",
#         }
#         return StreamingResponse(stream_response(), media_type="text/event-stream", headers=headers)

#     except Exception as e:
#         logger.error(f"Error initializing send_message: {str(e)}")
#         logger.error(traceback.format_exc())
#         raise HTTPException(status_code=500, detail=str(e))


@chat_router.post("/{chat_id}", response_model=None)
async def send_message(
    session_id: UUID,
    chat_id: UUID,
    request: SendMessageRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
    request_context: Request = None,
):
    try:
        logger.info(f"=== STREAM RESPONSE STARTED for chat_id: {chat_id}, session_id: {session_id}, user: {user.user_id} ===")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")

        user_id = user.user_id

        async def stream_response():
            try:
                yield f"data: {json.dumps({'debug': 'Stream response started'})}\n\n"

                def get_metadata_sync():
                    try:
                        logger.info(f"Fetching metadata for chat_id: {chat_id}, user_id: {user_id}")
                        metadata = db.query(ConversationMetadata).filter(
                            ConversationMetadata.metadata_id == chat_id,
                            ConversationMetadata.user_id == user_id,
                        ).first()
                        logger.info(f"Metadata found: {metadata is not None}")
                        return metadata
                    except Exception as e:
                        logger.error(f"Error fetching metadata: {str(e)}")
                        raise

                metadata = await asyncio.to_thread(get_metadata_sync)
                if not metadata:
                    logger.error(f"Chat not found for chat_id: {chat_id}")
                    yield f"data: {json.dumps({'error': 'Chat not found'})}\n\n"
                    return

                if getattr(request, "model_name", None):
                    model_name = request.model_name
                else:
                    model_name = f"{getattr(llm_config, 'DEFAULT_MODEL_NAME', 'llama3')}:{getattr(llm_config, 'MODEL_SIZE', 'latest')}"

                try:
                    logger.info(f"Ensuring model is loaded: {model_name}")
                    model_name = await asyncio.wait_for(ensure_model_loaded(model_name), timeout=10.0)
                    logger.info(f"Model loaded successfully: {model_name}")
                except asyncio.TimeoutError:
                    logger.warning(f"Timeout loading model {model_name}. Assuming model exists.")
                    model_name = "gpt-oss:20b"
                except Exception as e:
                    logger.error(f"Model load failed: {str(e)}")
                    yield f"data: {json.dumps({'error': f'Model load failed: {str(e)}'})}\n\n"
                    return

                try:
                    logger.info(f"Testing model availability: {model_name}")
                    test_response = await asyncio.to_thread(lambda: ollama.generate(model=model_name, prompt="test", stream=False))
                    logger.info(f"Model test successful: {test_response.get('response', 'No response')}")
                except Exception as e:
                    logger.error(f"Model test failed: {str(e)}")
                    yield f"data: {json.dumps({'error': f'Model test failed: {str(e)}'})}\n\n"
                    return

                history = buffer_memory.get_current_chat_context(str(chat_id))
                next_order = len(history) + 1
                logger.info(f"Retrieved history with {len(history)} messages, next_order: {next_order}")

                user_msg = ConversationHistory(
                    conversation_id=chat_id,
                    user_id=user_id,
                    session_id=session_id,
                    message_text=request.message_text,
                    message_role="user",
                    message_order=next_order,
                    write_status="written",
                )
                
                def save_user_msg_sync():
                    try:
                        logger.info(f"Saving user message for chat_id: {chat_id}")
                        db.add(user_msg)
                        db.commit()
                    except Exception as e:
                        logger.error(f"Error saving user message: {str(e)}")
                        raise
                
                await asyncio.to_thread(save_user_msg_sync)
                logger.info(f"User message saved for chat_id: {chat_id}")

                buffer_memory.update_buffer(str(chat_id), {"role": "user", "content": request.message_text})

                # Define generic EDA system prompt without OpenROAD references
                system_prompt = """
You are an expert in digital design and EDA automation with deep expertise in TCL scripting, HDL design, power analysis, and UPF management.

EXPERTISE FOCUS:
- TCL scripting for EDA tool automation and flow customization
- Synthesizable Verilog/SystemVerilog design and integration
- Power analysis and optimization using UPF and liberty files
- Debugging and optimizing EDA flows for ASIC/FPGA projects

RESPONSE REQUIREMENTS:
- Always produce complete, executable, production-ready code (TCL/Verilog) with explicit declarations, clean formatting, and no syntax errors
- Explain theory and practical implementation for each stage
- Provide detailed command syntax and parameter usage
- Use reusable procedures/functions for maintainability
- Include error handling, logging, and robust scripting patterns
- Present best practices and common pitfalls for EDA flows
- For HDL, include clock/reset logic and fully defined FSMs
- Support multiple usage scenarios with variations/examples

CODE VALIDATION REQUIREMENTS:
- Verify all command syntax against standard EDA tool documentation
- Use proper TCL error handling patterns with correct return value management
- Distinguish between command return codes and actual objects/data
- Include complete workflow dependencies and prerequisite steps
- Validate command flag existence and proper usage
- Ensure logical command sequencing and flow dependencies
- Test code completeness - no missing setup or context assumptions

RESPONSE STRUCTURE:
1. Concept Overview – Short, high-level explanation of what the script or design does
2. Technical Deep Dive – Methodology, rationale, and step-by-step flow
3. Complete Code – Fully working TCL or HDL (no missing parts, no mixed syntax)
4. Usage Example – How to run the script or integrate into a flow

GUIDELINES:
- Answer directly without internal reasoning steps
- Maintain clarity, conciseness, and actionability
- Focus on solutions that work in real EDA projects
- Use the most up-to-date commands and syntax for relevant tools
- Code must be ready to run in a clean EDA environment
- All commands must use verified syntax with existing flags and options
- Error handling must properly separate control flow from data objects
- Include complete design state setup when commands depend on loaded designs
- Validate command sequences follow proper tool flow requirements

QUALITY ASSURANCE:
- Commands execute without syntax errors in target environment
- Error handling covers realistic failure scenarios
- Code includes necessary prerequisites and dependencies
- Workflow logic follows proper tool operation sequence
- All variable assignments match expected data types
- Return values and error codes handled appropriately

TECHNICAL KNOWLEDGE BASE:
The following CLI commands are available for reference in the Astra Power Management Tool:

- clear: Clear the terminal screen. Example: `clear`
- check-upf: Run UPF verification, pretty-print violations, write detailed text log, and PUBLISH JSON. Example: `check-upf`
- graph-cell-leakage: Generate a leakage power chart of cells. Supports filtering to only used cells. Example: `graph-cell-leakage` or `graph-cell-leakage --used-cells`
- graph_vout_vector: Output Voltage Waveforms (vout only). Arguments: cell (str). Example: `graph_vout_vector <cell>`
- graph_dc_vector: Export DC current tables for a cell. Arguments: cell (str). Example: `graph_dc_vector <cell>`
- graph_prop_noise_vector: Export Prop Noise vector for a cell. Arguments: cell (str). Example: `graph_prop_noise_vector <cell>`
- graph_delay_slew_load: Export the timing table of the cell from certain pin to pin of a cell. Arguments: from_pin, to_pin, --cell <cell_name>. Example: `graph_delay_slew_load <from_pin> <to_pin> --cell <cell_name>`
- load-verilog: Loads the verilog file to the Astra Power Management Tool. Arguments: paths. Example: `load-verilog <path_1> <path_2>`
- load-lib: Loads one or more liberty files to the Astra Power Management Tool. Arguments: paths. Example: `load-lib <path_to_liberty> <path_to_liberty>`
- load-upf: Loads the upf file to the Astra Power Management Tool. Arguments: path_to_upf. Example: `load-upf <path_to_upf>`
- load-power-lib: Loads the power Liberty file to the Astra Power Management Tool. Arguments: paths. Example: `load-power-lib <path_to_power_ib>`
- get-libs: List libraries grouped by PVT name and show the PVT numeric condition. Example: `get-libs`
- set-lib: List libraries with an index and let the user choose one. Example: `set-lib`
- list-top: List the top module of the loaded design files. Example: `list-top`
- list-instances: List the instances available in the given module. Arguments: --module / -m <module_name>. Example: `list-instances --module <module_name>`
- find-instance: Search instances by PATTERN (supports globbing: *). Arguments: pattern (str). Example: `find-instance <pattern>`
- report-hierarchy: Display the module hierarchy of the loaded design. Supports interactive mode. Arguments: interactive. Example: `report-hierarchy -i`
- report-instance: Report details for INSTANCE_NAME. Supports globbing patterns. Arguments: instance_name (str). Example: `report-instance <instance_name>`
- list-cells: List the cells available in the verilog design. Arguments: pattern (str), --sc (standard cells), --hc (hierarchical cells). Example: `list-cells <pattern>`
- list-pins: List the pins available in certain cells. Arguments: cells. Example: `list-pins <cells>`
- list-lib-cells: List all cell names stored in every Liberty DB loaded. Arguments: pattern. Example: `list-lib-cells <pattern>`
- cell-leakage-stats: Gives the statistics of the Leakage power of cells in the loaded lib. Example: `cell-leakage-stats`
- list-lib-cell-area: Gives the lib cell area. Arguments: pattern, area_range. Example: `list-lib-cell-area <pattern>` or `list-lib-cell-area --range range_1 range_2`
- list-ports: List the ports available in the loaded verilog. Arguments: filter_str. Example: `list-ports --filter "direction=1"`
- report-pin: Gives the report of the pins available in the given cell. Arguments: cells. Example: `report-pin <cell_names>`
- list-lib-pins: Gives the pins available in the given liberty cell. Arguments: cell. Example: `list-lib-pins <cell>`
- upf-version: Gives the upf version used. Example: `upf-version`
- report-supply-port: Show detailed information for a UPF supply port. Arguments: port_name (str). Example: `report-supply-port <port_name>`
- report-power-domain: Show detailed information for a UPF power domain. Arguments: domain_name (str). Example: `report-power-domain <domain_name>`
- list-supply-ports: Lists the supply ports available in the loaded UPF. Example: `list-supply-ports`
- list-supply-sets: List UPF supply sets from the current upf object. Example: `list-supply-sets`
- list-supply-nets: List UPF supply nets from the current upf object. Example: `list-supply-nets`
- list-power-domains: List UPF domains. Example: `list-power-domains`
- list-level-shifters: List UPF level shifters by name. Example: `list-level-shifters`
- list-retention-cells: List UPF retention rules by name. Example: `list-retention-cells`
- list-power-switches: List UPF power switches by name. Example: `list-power-switches`
- load-db: Load DB binary snapshot (and UPF by default) into globals db and upf. Arguments: path_to_bin, with_upf. Example: `load-db <path_to_bin>`
- save-db: Save current DB (and UPF by default) to a binary snapshot. Arguments: path_to_bin, with_upf. Example: `save-db <path_to_bin>`
- clear-db: Reset in-memory DB, LIB, and UPF to fresh empty objects. Example: `clear-db`

USER QUESTION:
{user_query}

COMPREHENSIVE EXPERT RESPONSE:
"""

                # Create full prompt with user query
                full_prompt = system_prompt.format(user_query=request.message_text)

                conversation_messages = []
                for msg in buffer_memory.get_current_chat_context(str(chat_id)):
                    role = msg.get("role") or msg.get("message_role") or "user"
                    content = msg.get("content") or msg.get("message_text") or ""
                    conversation_messages.append({"role": role, "content": content})

                conversation_messages.append({"role": "system", "content": system_prompt})
                conversation_messages.append({"role": "user", "content": request.message_text})

                async def async_ollama_stream():
                    q = queue.Queue()

                    def producer():
                        try:
                            logger.info(f"Starting ollama.chat with model: {model_name}")
                            response = ollama.chat(
                                model=model_name,
                                messages=conversation_messages,
                                options=getattr(llm_config, "LLM_OPTIONS", {}),
                                stream=True,
                                think=False
                            )
                            logger.info(f"Ollama.chat returned iterator: {type(response)}")
                            for chunk in response:
                                logger.debug(f"Produced chunk: {chunk}")
                                q.put(chunk)
                            q.put(None)
                        except Exception as e:
                            logger.error(f"Ollama producer error: {str(e)}")
                            q.put(e)

                    thread = threading.Thread(target=producer)
                    thread.start()

                    loop = asyncio.get_running_loop()
                    while True:
                        try:
                            chunk = await loop.run_in_executor(None, lambda: q.get(timeout=10))
                            if chunk is None:
                                logger.info("Ollama stream completed")
                                break
                            if isinstance(chunk, Exception):
                                logger.error(f"Error in stream chunk: {str(chunk)}")
                                raise chunk
                            yield chunk
                        except queue.Empty:
                            logger.error("Ollama stream timed out waiting for chunks")
                            raise HTTPException(status_code=500, detail="Ollama stream timed out")
                        except Exception as e:
                            logger.error(f"Error in async_ollama_stream: {str(e)}")
                            raise

                    thread.join()

                message_id = str(uuid4())
                full_message = ""
                chunk_buffer = ""
                chunk_count = 0

                BATCH_CHUNKS = 8
                BATCH_CHARS = 200

                try:
                    async for chunk in async_ollama_stream():
                        content = chunk.get("message", {}).get("content", "")
                        if content:
                            full_message += content
                            chunk_buffer += content
                            chunk_count += 1
                            logger.debug(f"Processed chunk {chunk_count}: {content}")

                            if chunk_count >= BATCH_CHUNKS or len(chunk_buffer) >= BATCH_CHARS:
                                json_data = await asyncio.to_thread(json.dumps, {
                                    "message_id": message_id,
                                    "message_text": chunk_buffer,
                                    "message_role": "assistant",
                                })
                                yield f"data: {json_data}\n\n"
                                chunk_buffer, chunk_count = "", 0
                except asyncio.CancelledError:
                    logger.info(f"Stream cancelled by user for chat_id: {chat_id}")
                    # Save partial response before stopping
                    if full_message.strip():
                        asyncio.create_task(
                            save_assistant_message_async(
                                db, chat_id, user_id, session_id, full_message, next_order + 1, metadata, request.message_text
                            )
                        )
                    yield f"data: {json.dumps({'stopped': True, 'message': 'Response stopped by user'})}\n\n"
                    return

                if chunk_buffer:
                    json_data = await asyncio.to_thread(json.dumps, {
                        "message_id": message_id,
                        "message_text": chunk_buffer,
                        "message_role": "assistant",
                    })
                    yield f"data: {json_data}\n\n"
                    logger.info(f"Flushed residual chunk for message_id: {message_id}")

                asyncio.create_task(
                    save_assistant_message_async(
                        db, chat_id, user_id, session_id, full_message, next_order + 1, metadata, request.message_text
                    )
                )

                yield "data: [DONE]\n\n"
                logger.info(f"Stream response completed for chat_id: {chat_id}")

            except Exception as e:
                logger.error(f"Error in stream_response: {str(e)}")
                logger.error(traceback.format_exc())
                json_data = await asyncio.to_thread(json.dumps, {'error': {'message': str(e), 'type': type(e).__name__}})
                yield f"data: {json_data}\n\n"

        headers = {
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
        return StreamingResponse(stream_response(), media_type="text/event-stream", headers=headers)

    except Exception as e:
        logger.error(f"Error initializing send_message: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@chat_router.get("/{chat_id}", response_model=GetChatMessagesResponse)
async def get_chat_messages(
    session_id: UUID,
    chat_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Session ID: {session_id}, Chat ID: {chat_id}")
        logger.info(f"DB Session: {db}")
        logger.info(f"User: {user}")
        logger.info(f"Session: {session}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        return ChatService.get_chat_messages(db, chat_id, session_id, user)
    except Exception as e:
        logger.error(f"Error in get_chat_messages endpoint: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@chat_router.post("/{chat_id}/share", response_model=ShareChatResponse)
async def share_chat(
    session_id: UUID,
    chat_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Sharing chat for chat_id: {chat_id}, session_id: {session_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        return await ChatService.share_chat(db, chat_id, user)
    except Exception as e:
        logger.error(f"Error in share_chat: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@shared_chat_router.get("/shared/{share_token}", response_model=SharedChatResponse)
async def access_shared_chat(share_token: str, db: Session = Depends(get_db)):
    try:
        logger.info(f"Accessing shared chat with share_token: {share_token}")
        return ChatService.access_shared_chat(db, share_token)
    except Exception as e:
        logger.error(f"Error in access_shared_chat: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))