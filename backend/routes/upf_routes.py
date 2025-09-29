import os
import logging
import json
from uuid import uuid4, UUID
from threading import Lock
from fastapi import APIRouter, Request, HTTPException, Query, Depends
from fastapi.responses import StreamingResponse, JSONResponse
from sqlalchemy.orm import sessionmaker
from backend.models.base import engine, get_db
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from backend.config.llm_config import upf_config
from backend.services.upf_service import broadcast_progress
from backend.services.upf_graph import upf_app_graph
from backend.models.upf_models import StartRequest, ResumeRequest, GraphResponse, UPFGenerationState
from backend.models.users import User
from backend.services.auth_service import get_current_user, get_current_session
from backend.services.conversation_buffer_memory import ConversationBufferMemory
from backend.services.notification_service import notification_service
from backend.services.upf_service import UPFChatGPTLLM
from sqlalchemy.orm import Session
from sqlalchemy import func
import asyncio
import redis.asyncio as aioredis
from typing import AsyncGenerator
from backend.services.upf_service import upf_rag_search
from langchain.schema import SystemMessage, HumanMessage
from pydantic import BaseModel
from datetime import datetime

# Configure logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# DB session maker
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
buffer_memory = ConversationBufferMemory()

router = APIRouter(prefix="/upf", tags=["upf"])

class ChatRequest(BaseModel):
    query: str
    conversation_id: str = None
    thread_id: str = None
    model_name: str = None
    use_violation_logs: bool = False

async def save_assistant_message_async(db, conversation_id, user_id, session_id, full_message, message_order, metadata, query):
    try:
        logger.info(f"Attempting to save assistant message: conversation_id={conversation_id}, order={message_order}, message_text='{full_message[:50]}...'")
        thread_id = getattr(metadata, 'thread_id', None)
        assistant_msg = ConversationHistory(
            conversation_id=conversation_id,
            user_id=user_id,
            session_id=session_id,
            message_text=full_message,
            message_role="assistant",
            message_order=message_order,
            message_type="upf_chat",
            upf_data={"thread_id": thread_id, "stage": "response"},
            write_status="written",
            is_streaming=False
        )
        db.add(assistant_msg)

        logger.debug(f"Updating metadata for conversation_id={conversation_id}")
        metadata.message_count = (db.query(func.count(ConversationHistory.message_id))
                                 .filter(ConversationHistory.conversation_id == conversation_id).scalar() or 0) + 1
        metadata.updated_at = datetime.utcnow()
        db.merge(metadata)

        db.commit()
        logger.info(f"Assistant message saved successfully for conversation_id={conversation_id}, order={message_order}")
    except Exception as e:
        logger.error(f"Failed to save assistant message: {str(e)}")
        db.rollback()
        with open("failed_responses.log", "a") as f:
            f.write(f"{datetime.utcnow()}: {conversation_id}: {full_message}\n")
        raise

@router.post("/chat", response_description="Normal chat with RAG for UPF-related queries")
async def chat_with_rag(
    request: ChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    request_context: Request = None
):
    """Handle a text query with RAG and stream a response using the UPF-tuned LLM."""
    logger.info(f"=== STREAM RESPONSE STARTED for query: '{request.query[:50]}...', conversation_id: {request.conversation_id}, user: {user.user_id} ===")

    # Generate or validate conversation_id
    conversation_id = str(request.conversation_id or uuid4())
    model_name = request.model_name or upf_config.DEFAULT_MODEL_NAME
    user_id = user.user_id

    # Validate or create conversation metadata
    def get_metadata_sync():
        try:
            logger.info(f"Fetching metadata for conversation_id: {conversation_id}, user_id: {user_id}")
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == conversation_id,
                ConversationMetadata.user_id == user_id
            ).first()
            if not metadata and request.conversation_id:
                logger.error(f"Conversation ID {conversation_id} not found")
                raise HTTPException(status_code=404, detail="Conversation not found")
            elif not metadata:
                metadata = ConversationMetadata(
                    metadata_id=conversation_id,
                    user_id=user_id,
                    session_id=str(uuid4()),
                    title="UPF Chat",
                    message_count=0,
                    total_tokens=0
                )
                db.add(metadata)
                db.commit()
                db.refresh(metadata)
                logger.info(f"Created new conversation metadata: {conversation_id}")
            return metadata
        except Exception as e:
            logger.error(f"Error fetching/creating metadata: {str(e)}")
            raise

    try:
        metadata = await asyncio.to_thread(get_metadata_sync)
    except Exception as e:
        logger.error(f"Failed to fetch metadata: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch conversation metadata: {str(e)}")

    async def stream_response():
        try:
            yield f"data: {json.dumps({'debug': 'Stream response started', 'conversation_id': conversation_id})}\n\n"

            # Save user message
            next_order = db.query(func.max(ConversationHistory.message_order)).filter(
                ConversationHistory.conversation_id == conversation_id
            ).scalar() or 0
            next_order += 1

            user_msg = ConversationHistory(
                conversation_id=conversation_id,
                user_id=user_id,
                session_id=metadata.session_id,
                message_text=request.query,
                message_role="user",
                message_order=next_order,
                message_type="upf_chat",
                upf_data={"stage": "query"},
                write_status="written",
                is_streaming=False
            )

            def save_user_msg_sync():
                try:
                    logger.info(f"Saving user message for conversation_id: {conversation_id}")
                    db.add(user_msg)
                    db.commit()
                except Exception as e:
                    logger.error(f"Error saving user message: {str(e)}")
                    raise

            await asyncio.to_thread(save_user_msg_sync)
            logger.info(f"User message saved for conversation_id: {conversation_id}")
            buffer_memory.update_buffer(conversation_id, {"role": "user", "content": request.query})
            history = buffer_memory.get_current_chat_context(conversation_id)
            logger.info(f"Retrieved chat history for conversation_id {conversation_id}: {json.dumps(history, default=str)}")
            # Perform RAG search
            conversation_messages = []
            for msg in history:
                role = msg.get("role") or msg.get("message_role") or "user"
                content = msg.get("content") or msg.get("message_text") or ""
                conversation_messages.append({"role": role, "content": content})
            logger.info(f"Formatted conversation messages for prompt: {json.dumps(conversation_messages, default=str)}")
            try:
                rag_result = await upf_rag_search.ainvoke({
                    "query": request.query,
                    "k": 5,
                    "conversation_id": conversation_id
                })
            except Exception as e:
                logger.error(f"RAG search error: {str(e)}")
                await broadcast_progress({
                    "message": f"Chat: RAG search error: {str(e)}",
                    "conversation_id": conversation_id,
                    "message_type": "upf_error",
                    "stage": "rag_search",
                    "is_streaming": True
                })
                yield f"data: {json.dumps({'error': f'RAG search error: {str(e)}', 'conversation_id': conversation_id})}\n\n"
                return

            rag_context = rag_result if not rag_result.startswith("ERROR") else ""

            # Format logs for violation prompt
            formatted_logs = "No violation logs available"
            if request.use_violation_logs and notification_service.latest_logs:
                formatted_logs = "Violations:\n"
                for idx, log in enumerate(notification_service.latest_logs, 1):
                    formatted_logs += f"{idx}. Type: {log['type']}, Summary: {log['summary']}, Details: {log['details']}\n"

            # Select prompt based on use_violation_logs
            llm = UPFChatGPTLLM(model=model_name)
            reference_upf = """
upf_version 2.1
#################################################################
#attribute setting
###############################################################
set_design_attributes -elements {.} -attribute enable_bias true
set_design_attributes -elements {.} -attribute correlated_supply_group "{VDD_1 VDD_3}"
set_design_attributes -elements {.} -attribute {domain_interface_def 1.0}

##############################################################################
# Supply Set Declaration
#############################################################################
create_supply_set supplyset1
create_supply_set supplyset2
create_supply_set supplyset3
############################################################################
# Supply Set State Defination
############################################################################

add_power_state supplyset1 \
     -state { NOM -supply_expr {power == {FULL_ON 0.675 0.75 0.825} && ground == {FULL_ON 0 0 0} && nwell == {FULL_ON 0.675 0.75 0.825} && pwell == { FULL_ON 0 0 0}} -simstate NORMAL } \
     -state { OD -supply_expr {power == {FULL_ON 0.765 0.85 0.935} && ground == {FULL_ON 0 0 0} && nwell == {FULL_ON 0.765 0.85 0.935} && pwell == { FULL_ON 0 0 0}} -simstate NORMAL } \
     -state { OFF -supply_expr {power == {OFF} && ground == {FULL_ON 0 0 0} && nwell == {OFF} && pwell == { FULL_ON 0 0 0}} -simstate CORRUPT } 
     
add_power_state supplyset2 \
     -state { NOM -supply_expr {power == {FULL_ON 0.675 0.75 0.825} && ground == {FULL_ON 0 0 0} && nwell == {FULL_ON 0.675 0.75 0.825} && pwell == { FULL_ON 0 0 0}} -simstate NORMAL } \
     -state { OD -supply_expr {power == {FULL_ON 0.765 0.85 0.935} && ground == {FULL_ON 0 0 0} && nwell == {FULL_ON 0.765 0.85 0.935} && pwell == { FULL_ON 0 0 0}} -simstate NORMAL } \
     -state { OFF -supply_expr {power == {OFF} && ground == {FULL_ON 0 0 0} && nwell == {OFF} && pwell == { FULL_ON 0 0 0}} -simstate CORRUPT }
     
add_power_state supplyset3 \
     -state { NOM -supply_expr {power == {FULL_ON 0.675 0.75 0.825} && ground == {FULL_ON 0 0 0} && nwell == {FULL_ON 0.675 0.75 0.825} && pwell == { FULL_ON 0 0 0}} -simstate NORMAL } \
     -state { OD -supply_expr {power == {FULL_ON 0.765 0.85 0.935} && ground == {FULL_ON 0 0 0} && nwell == {FULL_ON 0.765 0.85 0.935} && pwell == { FULL_ON 0 0 0}} -simstate NORMAL } \
     -state { OFF -supply_expr {power == {OFF} && ground == {FULL_ON 0 0 0} && nwell == {OFF} && pwell == { FULL_ON 0 0 0}} -simstate CORRUPT }
     
################################################################################
# Power Domain creation
################################################################################

create_power_domain PD_2 -elements {.} \
        -supply "primary supplyset3" \
        -available_supplies "supplyset1 supplyset2"
        
create_power_domain PD_1 -elements "module_instance1" \
        -supply "primary supplyset1" \
        -available_supplies "supplyset2"
        
create_power_domain PD_1 -elements \
       {module_instance2 module_instance3 \
       module_instance4 module_instance5 \
       module_instance6 } -update
       
#################################################################################
# Power Domain State Table
#################################################################################

add_power_state PD_1 \
         -state {PSTATE_1 -logic_expr {supplyset1==OD&&supplyset2==NOM} } \

add_power_state PD_2 \
         -state {PSTATE_1 -logic_expr {supplyset3==OD&&supplyset1==OD&&supplyset2==NOM&&PD_1==PSTATE_1 } } \
         
#################################################################################
# Supply Port/Net Creation and Connection
#################################################################################

create_supply_port "VSS" -direction "in"
create_supply_net "VSS"
connect_supply_net "VSS" -ports "VSS"

create_supply_port "VDD_1" -direction "in"
create_supply_net "VDD_1"
connect_supply_net "VDD_1" -ports "VDD_1"

create_supply_port "VDD_2" -direction "in"
create_supply_net "VDD_2"
connect_supply_net "VDD_2" -ports "VDD_2"

create_supply_port "VDD_3" -direction "out"
create_supply_net "VDD_3" -resolve "parallel"
connect_supply_net "VDD_3" -ports "VDD_3"

#################################################################################
# Supply Set update with power/ground/nwell/pwell 
#################################################################################
create_supply_set supplyset1 \
     -function "power VDD_1" \
     -function "ground VSS" \
     -function "nwell VDD_1" \
     -function "pwell VSS" \
     -update
     
create_supply_set supplyset2 \
     -function "power VDD_2" \
     -function "ground VSS" \
     -function "nwell VDD_2" \
     -function "pwell VSS" \
     -update
     
create_supply_set supplyset3 \
     -function "power VDD_3" \
     -function "ground VSS" \
     -function "nwell VDD_1" \
     -function "pwell VSS" \
     -update

################################################################################
# Power Switch Creation
################################################################################
create_power_switch switch1 -domain PD_2 -supply_set supplyset1 -output_supply_port {VDD VDD_3} -input_supply_port {TVDD VDD_1} -control_port {NSLEEPIN io_control_power_down_pre_port} -ack_port {NSLEEPOUT io_ack_power_down_pre_port {NSLEEPIN}} -on_state {SWITCH_ON TVDD {~NSLEEPIN}} -off_state {SWITCH_OFF {NSLEEPIN}}

create_power_switch switch2 -domain PD_2 -supply_set supplyset1 -output_supply_port {VDD VDD_3} -input_supply_port {TVDD VDD_1} -control_port {NSLEEPIN io_control_power_down_all_port} -ack_port {NSLEEPOUT io_ack_power_down_all_port {NSLEEPIN}} -on_state {SWITCH_ON TVDD {~NSLEEPIN}} -off_state {SWITCH_OFF {NSLEEPIN}}

################################################################################
# IP UPF Load
################################################################################

connect_supply_net VDD_1 -ports {module_instance3/VDD_1}
connect_supply_net VDD_3 -ports {module_instance3/VDD_3}
connect_supply_net VSS -ports {module_instance/VSS}

connect_supply_net VDD_1 -ports {module_instance4/VDD_1}
connect_supply_net VDD_3 -ports {module_instance4/VDD_3}
connect_supply_net VSS -ports {module_instance4/VSS}

connect_supply_net VDD_1 -ports {module_instance0/VDD_1}
connect_supply_net VDD_3 -ports {module_instance0/VDD_3}
connect_supply_net VSS -ports {module_instance0/VSS}

connect_supply_net VDD_1 -ports {module_instance1/VDD_1}
connect_supply_net VDD_3 -ports {module_instance1/VDD_3}
connect_supply_net VSS -ports {module_instance1/VSS}

connect_supply_net VDD_1 -ports {module_instance2/VDD_1}
connect_supply_net VDD_3 -ports {module_instance2/VDD_3}
connect_supply_net VSS -ports {module_instance2/VSS}

connect_supply_net VDD_1 -ports {module_instance5/VDD_1}
connect_supply_net VDD_3 -ports {module_instance5/VDD_3}
connect_supply_net VSS -ports {module_instance5/VSS}

################################################################################
# HIP connections
################################################################################

connect_supply_net VDD_2 -ports {axi_ram/memory/mem/mem_128x64_128x64_0x0/ram_0_0/VDDM}
connect_supply_net VDD_1 -ports {axi_ram/memory/mem/mem_128x64_128x64_0x0/ram_0_0/VDD}
connect_supply_net VSS -ports {axi_ram/memory/mem/mem_128x64_128x64_0x0/ram_0_0/VSS}

connect_supply_net VDD_3 -ports {sd_ram/memory/mem/mem_128x64_128x64_0x0/ram_0_0/VDDHD_DR}
connect_supply_net VDD_2 -ports {sd_ram/memory/mem/mem_64x261_64x262_0x0/ram_0_0/VDDM}
connect_supply_net VDD_1 -ports {sd_ram/memory/mem/mem_64x261_64x262_0x0/ram_0_0/VDD}
connect_supply_net VSS -ports {sdram/memory/mem/mem_64x261_64x262_0x0/ram_0_0/VSS}

################################################################################
# AON connections
################################################################################

#AON Cell Connections for domain: PD_1

connect_supply_net VDD_1 -ports {memory1/buf_aon/TVDD}
connect_supply_net VDD_1 -ports {memory2/buf_aon/TVDD}

################################################################################
# Retention Strategy Creation
################################################################################

set_retention retention1 -domain PD_2 -retention_supply_set supplyset2 -elements {module_instance1/reg_8_} -save_signal {io_ret_save_signal high} -restore_signal {io_ret_restore_signal high}
map_retention_cell retention1 \
      -domain "PD_1" \
      -lib_cells "RET*VNSJDSS*HSGFSFJ6372GD*"
      
################################################################################
# Isolation Strategy Creation
################################################################################

set_isolation isolation1 \
      -domain "PD_2" \
      -elements "element6 element7 element8 element9 element10" \
      -location "self" \
      -clamp_value "0" \
      -isolation_signal "io_isolation_en" \
      -isolation_sense "high" \
      -isolation_supply_set "supplyset1"

set_isolation isolation2 \
      -domain "PD_1" \
      -applies_to "inputs" \
      -source "supplyset3" \
      -sink "supplyset1" \
      -location "self" \
      -clamp_value "0" \
      -isolation_signal "io_isolation_en" \
      -isolation_sense "high" \
      -isolation_supply_set "supplyset1"
      
set_isolation no_isolation2 -domain PD_1 -elements {element1 element2 element3 element4 element5} -no_isolation 

################################################################################
# SPA for Input ports
################################################################################

set_port_attributes -ports "io_iso_suspend io_iso_on io_ret_save_signal io_Iso_enable" -driver_supply "VDD_2"
"""
            if request.use_violation_logs:
                print(formatted_logs)
                prompt = f"""Answer the following query with a focus on analyzing UPF violations, particularly those related to the provided log data. Use the IEEE 1801 standards (IEEE 1801-2013 for UPF-2.1, IEEE 1801-2014 for UPF-3.0) to explain the violations and suggest potential resolutions. Provide a clear, concise response. if you no violations just simplr say no violations here.
                             no proceeding further
have the below code as an refernce one alone and use some examplefrom to provide error resolve suggestion

{reference_upf}


Query: {request.query}
Violation Logs: {formatted_logs}
Context: {rag_context}
Conversation History: {conversation_messages}"""
            else:
                prompt = f"""Answer the following query using the provided context and conversation history. Focus on UPF-related information and IEEE 1801 standards. Provide a clear, concise response.

Query: {request.query}
Context: {rag_context}
Conversation History: {conversation_messages}"""

            full_message = ""
            chunk_buffer = ""
            chunk_count = 0
            BATCH_CHUNKS = 8
            BATCH_CHARS = 200
            message_id = str(uuid4())

            try:
                async for chunk in llm.stream(
                    [
                        SystemMessage(content="You are an expert in UPF (IEEE 1801). IEEE 1801-2013 is the standard for UPF-2.1. IEEE 1801-2014 is the standard for UPF-3.0. Map to the correct IEEE version when answering."),
                        HumanMessage(content=prompt)
                    ],
                    conversation_id=conversation_id
                ):
                    content = chunk.content if hasattr(chunk, 'content') else ""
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
                                "conversation_id": conversation_id
                            })
                            yield f"data: {json_data}\n\n"
                            chunk_buffer, chunk_count = "", 0
            except asyncio.CancelledError:
                logger.info(f"Stream cancelled by user for conversation_id: {conversation_id}")
                if full_message.strip():
                    asyncio.create_task(
                        save_assistant_message_async(
                            db, conversation_id, user_id, metadata.session_id, full_message, next_order + 1, metadata, request.query
                        )
                    )
                yield f"data: {json.dumps({'stopped': True, 'message': 'Response stopped by user', 'conversation_id': conversation_id})}\n\n"
                return
            except Exception as e:
                logger.error(f"LLM stream error: {str(e)}")
                yield f"data: {json.dumps({'error': f'LLM stream error: {str(e)}', 'conversation_id': conversation_id})}\n\n"
                return

            if chunk_buffer:
                json_data = await asyncio.to_thread(json.dumps, {
                    "message_id": message_id,
                    "message_text": chunk_buffer,
                    "message_role": "assistant",
                    "conversation_id": conversation_id
                })
                yield f"data: {json_data}\n\n"
                logger.info(f"Flushed residual chunk for message_id: {message_id}")

            # Save assistant message
            if full_message.strip():
                await save_assistant_message_async(
                    db, conversation_id, user_id, metadata.session_id, full_message, next_order + 1, metadata, request.query
                )
                await broadcast_progress({
                    "message": f"Chat: Response generated: {full_message[:50]}...",
                    "conversation_id": conversation_id,
                    "message_type": "upf_chat",
                    "stage": "generate_response",
                    "is_streaming": True
                })

            yield "data: [DONE]\n\n"
            logger.info(f"Stream response completed for conversation_id: {conversation_id}")

        except Exception as e:
            logger.error(f"Error in stream_response: {str(e)}")
            json_data = await asyncio.to_thread(json.dumps, {'error': {'message': str(e), 'type': type(e).__name__}, 'conversation_id': conversation_id})
            yield f"data: {json_data}\n\n"

    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
        "Access-Control-Allow-Origin": request_context.headers.get("origin", os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")),
        "Access-Control-Allow-Credentials": os.getenv("CORS_ALLOW_CREDENTIALS", "true"),
        "Access-Control-Allow-Methods": os.getenv("CORS_ALLOW_METHODS", "*"),
        "Access-Control-Allow-Headers": os.getenv("CORS_ALLOW_HEADERS", "*")
    }
    return StreamingResponse(stream_response(), media_type="text/event-stream", headers=headers)

async def custom_exception_handler(request: Request, exc: Exception):
    logger.error(f"UPF endpoint error: {request.method} {request.url} - {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={"detail": f"UPF Generation Error: {str(exc)}"},
        headers={
            "Access-Control-Allow-Origin": request.headers.get("origin", os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")),
            "Access-Control-Allow-Credentials": os.getenv("CORS_ALLOW_CREDENTIALS", "true"),
            "Access-Control-Allow-Methods": os.getenv("CORS_ALLOW_METHODS", "*"),
            "Access-Control-Allow-Headers": os.getenv("CORS_ALLOW_HEADERS", "*"),
        },
    )

async def run_upf_graph(input_state: dict, config: dict) -> GraphResponse:
    logger.info(f"Running UPF generation graph with config: {json.dumps(config, default=str)}")
    try:
        result = await upf_app_graph.ainvoke(input_state, config)
        state = upf_app_graph.get_state(config)
        thread_id = config["configurable"]["thread_id"]
        conversation_id = input_state["conversation_id"]
        
        run_status = state.values.get("run_status", "finished")
        
        await broadcast_progress({
            "message": f"UPF generation graph state updated: run_status={run_status}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "run_status": run_status,
            "message_type": "upf_agent"
        })
        response = GraphResponse(
            thread_id=thread_id,
            conversation_id=conversation_id,
            run_status=run_status,
            current_stage=state.values.get("current_stage"),
            extracted_text=state.values.get("extracted_text"),
            summary=state.values.get("summary"),
            generated_upf=state.values.get("generated_upf"),
            issues=state.values.get("issues"),
            timings=state.values.get("timings"),
            progress_log=state.values.get("progress_log")
        )
        logger.info(f"GraphResponse: {json.dumps(response.dict(), default=str)}")
        return response
    except Exception as e:
        logger.error(f"UPF generation graph execution error: {str(e)}")
        await broadcast_progress({
            "message": f"UPF generation graph error: {str(e)}",
            "conversation_id": input_state["conversation_id"],
            "thread_id": config["configurable"]["thread_id"],
            "run_status": "error",
            "message_type": "upf_error"
        })
        raise

@router.post("/generate", response_model=GraphResponse, response_description="Start UPF generation from an image")
async def generate_upf(request: StartRequest):
    logger.info(f"Starting UPF generation for image: {request.image_source}, conversation_id: {request.conversation_id}")
    
    def validate_conversation():
        with SessionLocal() as db:
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == str(request.conversation_id)
            ).first()
            if not metadata:
                logger.error(f"Conversation ID {request.conversation_id} not found")
                raise HTTPException(status_code=404, detail="Conversation not found")
    await asyncio.to_thread(validate_conversation)
    
    thread_id = str(uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    initial_state = {
        "messages": [],
        "image_source": request.image_source,
        "extracted_text": "",
        "summary": "",
        "rag_context": "",
        "generated_upf": "",
        "issues": "",
        "needs_fix": False,
        "current_stage": "starting",
        "model_name": upf_config.DEFAULT_MODEL_NAME,
        "selected_version": None,
        "timings": {},
        "run_status": "starting",
        "progress_log": [],
        "thread_id": thread_id,
        "conversation_id": str(request.conversation_id),
        "query": request.query or "" 
    }
    
    await broadcast_progress({
        "message": f"Starting UPF generation for image: {request.image_source}",
        "conversation_id": str(request.conversation_id),
        "thread_id": thread_id,
        "run_status": "starting",
        "message_type": "upf_agent"
    })
    
    response = await run_upf_graph(initial_state, config)
    
    try:
        with SessionLocal() as db:
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == str(request.conversation_id)
            ).first()
            if not metadata:
                raise ValueError(f"Conversation metadata not found for ID: {request.conversation_id}")
            
            max_order = db.query(func.max(ConversationHistory.message_order)).filter(
                ConversationHistory.conversation_id == str(request.conversation_id)
            ).scalar() or 0
            next_order = max_order + 1
            
            upf_data = {
                "thread_id": thread_id,
                "run_status": response.run_status,
                "stage": response.current_stage or "starting"
            }
            
            history_entry = ConversationHistory(
                conversation_id=str(request.conversation_id),
                user_id=metadata.user_id,
                session_id=metadata.session_id,
                message_text=f"Started UPF generation for thread_id: {thread_id}",
                message_role="system",
                message_order=next_order,
                message_type="upf_agent",
                upf_stage="starting",
                upf_data=upf_data,
                is_streaming=True
            )
            db.add(history_entry)
            db.commit()
            db.refresh(history_entry)
            logger.info(
                f"Saved thread_id {thread_id} to ConversationHistory for conversation_id {request.conversation_id}. "
                f"Stored upf_data: {json.dumps(upf_data, default=str)}"
            )
    except Exception as e:
        logger.error(f"Failed to save to ConversationHistory: {str(e)}")
        await broadcast_progress({
            "message": f"Error saving to ConversationHistory: {str(e)}",
            "conversation_id": str(request.conversation_id),
            "thread_id": thread_id,
            "run_status": "error",
            "message_type": "upf_error"
        })
        raise HTTPException(status_code=500, detail=f"Failed to save thread data: {str(e)}")
    
    return response

@router.post("/resume", response_model=GraphResponse, response_description="Resume UPF generation with version or fix choice")
async def resume_upf(request: ResumeRequest):
    logger.info(f"Resume request received: {request.dict()}")
    logger.info(f"Request field types - thread_id: {type(request.thread_id)}, "
                f"conversation_id: {type(request.conversation_id)}, "
                f"selected_version: {type(request.selected_version)}, "
                f"fix_choice: {type(request.fix_choice)}")
    
    logger.info(f"Resuming UPF generation for thread_id: {request.thread_id}, conversation_id: {request.conversation_id}")
    
    async def validate_conversation_and_thread():
        with SessionLocal() as db:
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == str(request.conversation_id)
            ).first()
            if not metadata:
                logger.error(f"Conversation ID {request.conversation_id} not found")
                raise HTTPException(status_code=404, detail="Conversation not found")

            message = db.query(ConversationHistory).filter(
                ConversationHistory.conversation_id == str(request.conversation_id),
                ConversationHistory.message_type == 'upf_agent',
                ConversationHistory.upf_data['thread_id'].astext == str(request.thread_id)
            ).first()

            if not message:
                message = db.query(ConversationHistory).filter(
                    ConversationHistory.conversation_id == str(request.conversation_id),
                    ConversationHistory.message_type == 'upf_agent',
                    ConversationHistory.message_text.contains(str(request.thread_id))
                ).first()

            if not message:
                all_upf_messages = db.query(ConversationHistory).filter(
                    ConversationHistory.conversation_id == str(request.conversation_id),
                    ConversationHistory.message_type == 'upf_agent'
                ).all()
                upf_details = [(str(m.message_id), m.upf_data, m.message_text[:50] + '...' if m.message_text else '') for m in all_upf_messages]
                logger.error(
                    f"Thread ID {request.thread_id} not found for conversation ID {request.conversation_id}. "
                    f"Available UPF messages: {upf_details}"
                )
                raise HTTPException(status_code=404, detail="Thread not found in conversation")
            
            logger.info(f"Found thread ID {request.thread_id} in conversation ID {request.conversation_id} via message {message.message_id}")
            return message
    
    await validate_conversation_and_thread()
    
    config = {"configurable": {"thread_id": str(request.thread_id)}}
    
    try:
        current_state = upf_app_graph.get_state(config)
        if not current_state or not current_state.values:
            logger.warning(f"Invalid or expired thread_id: {request.thread_id}")
            new_thread_id = str(uuid4())
            await broadcast_progress({
                "message": f"Session expired for thread_id {request.thread_id}. Restarting with new thread_id {new_thread_id}.",
                "conversation_id": str(request.conversation_id),
                "thread_id": new_thread_id,
                "run_status": "restarted",
                "old_thread_id": str(request.thread_id),
                "message_type": "upf_error"
            })
            return GraphResponse(
                thread_id=new_thread_id,
                conversation_id=str(request.conversation_id),
                run_status="restarted",
                current_stage="restarted",
                extracted_text="",
                summary="",
                generated_upf="",
                issues="Session expired. Process restarted.",
                timings={},
                progress_log=[f"Restarted with new thread_id: {new_thread_id}"]
            )
        
        update_values = {}
        if request.selected_version:
            update_values["selected_version"] = request.selected_version or "2.1"
            await broadcast_progress({
                "message": f"Resuming UPF generation with version: {update_values['selected_version']}",
                "conversation_id": str(request.conversation_id),
                "thread_id": str(request.thread_id),
                "run_status": "resumed",
                "message_type": "upf_agent"
            })
        elif request.fix_choice:
            update_values["needs_fix"] = (request.fix_choice == "fix")
            update_values["fix_choice"] = request.fix_choice
            await broadcast_progress({
                "message": f"Resuming UPF generation with fix choice: {request.fix_choice}",
                "conversation_id": str(request.conversation_id),
                "thread_id": str(request.thread_id),
                "run_status": "resumed",
                "message_type": "upf_agent"
            })
        
        if update_values:
            upf_app_graph.update_state(config, update_values)
        
        if request.fix_choice == "fix":
            await broadcast_progress({
                "message": "Starting UPF code fixes...",
                "conversation_id": str(request.conversation_id),
                "thread_id": str(request.thread_id),
                "run_status": "fixing",
                "message_type": "upf_agent"
            })
        
        result = await upf_app_graph.ainvoke(None, config)
        final_state = upf_app_graph.get_state(config)
        combined_result = {**final_state.values, **(result or {})}
        
        response = GraphResponse(
            thread_id=str(request.thread_id),
            conversation_id=str(request.conversation_id),
            run_status=combined_result.get("run_status", "finished"),
            current_stage=combined_result.get("current_stage"),
            extracted_text=combined_result.get("extracted_text"),
            summary=combined_result.get("summary"),
            generated_upf=combined_result.get("generated_upf"),
            issues=combined_result.get("issues"),
            timings=combined_result.get("timings"),
            progress_log=combined_result.get("progress_log", [])
        )
        logger.info(f"Resume response: {json.dumps(response.dict(), default=str)}")
        return response
    except Exception as e:
        logger.error(f"UPF resume error: {str(e)}")
        await broadcast_progress({
            "message": f"UPF resume error: {str(e)}",
            "conversation_id": str(request.conversation_id),
            "thread_id": str(request.thread_id),
            "run_status": "error",
            "message_type": "upf_error"
        })
        raise

@router.get("/", response_description="UPF Generator API root endpoint")
async def upf_root():
    logger.debug("UPF root endpoint accessed")
    return {
        "message": "UPF Generator API is running. Use /docs for Swagger UI.",
        "status": "healthy",
        "version": os.getenv("APP_VERSION", "1.0.0"),
        "environment": os.getenv("ENVIRONMENT", "development")
    }

@router.get("/progress")
async def upf_progress_stream(
    conversation_id: str = Query(..., description="Conversation ID to subscribe to progress updates"),
    request: Request = None
):
    logger.info(f"SSE connection requested for conversation_id: {conversation_id}")
    
    try:
        UUID(conversation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid conversation_id format (must be UUID)")
    
    async def event_generator() -> AsyncGenerator[str, None]:
        redis_client = None
        pubsub = None
        try:
            redis_client = aioredis.from_url(upf_config.REDIS_URL)
            channel = f"chat_progress_{conversation_id}"
            pubsub = redis_client.pubsub()
            await pubsub.subscribe(channel)
            logger.info(f"SSE subscribed to Redis channel: {channel}")
            
            yield f"data: {json.dumps({'type': 'connected', 'channel': channel})}\n\n"
            
            async for message in pubsub.listen():
                if message['type'] == 'message':
                    try:
                        data = json.loads(message['data'])
                        if data.get('conversation_id') == conversation_id:
                            yield f"data: {json.dumps(data)}\n\n"
                            logger.debug(f"SSE sent progress: {data.get('message', 'Unnamed event')[:50]}...")
                    except json.JSONDecodeError:
                        logger.warning(f"Non-JSON message received: {message['data']}")
                        yield f"data: {json.dumps({'type': 'raw_message', 'content': message['data']})}\n\n"
                elif message['type'] == 'disconnect':
                    logger.info(f"SSE disconnected from channel: {channel}")
                    break
                
        except asyncio.CancelledError:
            logger.info(f"SSE connection cancelled for conversation_id: {conversation_id}")
        except Exception as e:
            logger.error(f"SSE error for conversation_id {conversation_id}: {str(e)}")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        finally:
            if pubsub:
                await pubsub.unsubscribe(channel)
            if redis_client:
                await redis_client.close()
            logger.info(f"SSE connection closed for conversation_id: {conversation_id}")
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Cache-Control",
            "X-Accel-Buffering": "no",
        }
    )

@router.get("/result", response_description="Get UPF generation result by thread ID")
async def get_upf_result(thread_id: str, conversation_id: str):
    logger.info(f"Fetching UPF result for thread_id: {thread_id}, conversation_id: {conversation_id}")
    
    try:
        with SessionLocal() as db:
            message = db.query(ConversationHistory).filter(
                ConversationHistory.conversation_id == conversation_id,
                ConversationHistory.message_type == 'upf_agent',
                ConversationHistory.upf_data['thread_id'].astext == thread_id
            ).order_by(ConversationHistory.message_order.desc()).first()
            
            if not message:
                logger.error(f"No UPF result found for thread_id: {thread_id}, conversation_id: {conversation_id}")
                raise HTTPException(status_code=404, detail="UPF result not found")
            
            upf_data = message.upf_data
            result = {
                "upf_code": upf_data.get("generated_upf", ""),
                "summary": upf_data.get("summary", ""),
                "issues": upf_data.get("issues", ""),
                "stage": upf_data.get("stage", "completed"),
                "run_status": upf_data.get("run_status", "finished"),
                "message_text": message.message_text,
            }
            
            logger.info(f"UPF result fetched: {json.dumps(result, default=str)}")
            return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching UPF result: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch UPF result: {str(e)}")

class RAGTestRequest(BaseModel):
    query: str
    k: int = 15
    conversation_id: str = None
    thread_id: str = None

@router.post("/test/rag")
async def test_rag(request: RAGTestRequest):
    logger.info(f"Testing RAG with query: {request.query}, k={request.k}, conversation_id={request.conversation_id}, thread_id={request.thread_id}")
    try:
        result = await upf_rag_search.ainvoke({
            "query": request.query,
            "k": request.k,
            "conversation_id": request.conversation_id,
            "thread_id": request.thread_id
        })
        return {"status": "success", "context": result}
    except Exception as e:
        logger.error(f"RAG test error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"RAG test failed: {str(e)}")