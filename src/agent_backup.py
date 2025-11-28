import logging
import json
import os

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    cli,
    inference,
    room_io,
    function_tool,
    RunContext,
)
from livekit.plugins import noise_cancellation, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel
from datetime import datetime
from typing import List, Dict, Any, Optional
import sqlite3

logger = logging.getLogger("agent")

load_dotenv(".env.local")

TUTOR_CONTENT_FILE = "shared-data/day4_tutor_content.json"
COMPANY_FILE = "shared-data/company_faq.json"
LEAD_CURRENT_FILE = "shared-data/lead_current.json"
LEADS_FILE = "shared-data/leads.json"
FRAUD_DB_PATH = "shared-data/fraud_cases.db"


def load_tutor_content():
    """Load tutor concepts from JSON file."""
    if os.path.exists(TUTOR_CONTENT_FILE):
        with open(TUTOR_CONTENT_FILE, "r") as f:
            return json.load(f)
    return []


def _safe_write_json(path: str, data: Any):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def load_company_faq() -> Dict[str, Any]:
    if os.path.exists(COMPANY_FILE):
        with open(COMPANY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"company": {}, "faqs": []}


# ============ Fraud Database Helpers ============

def get_fraud_case_by_username(username: str) -> Optional[Dict[str, Any]]:
    """Retrieve a pending fraud case for the given username."""
    if not os.path.exists(FRAUD_DB_PATH):
        return None
    
    conn = sqlite3.connect(FRAUD_DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT * FROM fraud_cases 
        WHERE LOWER(userName) = LOWER(?) 
        AND status = 'pending_review'
        ORDER BY created_at DESC
        LIMIT 1
    """, (username,))
    
    row = cursor.fetchone()
    conn.close()
    
    if row:
        return dict(row)
    return None


def update_fraud_case_status(case_id: int, status: str, outcome: str):
    """Update fraud case status and outcome."""
    if not os.path.exists(FRAUD_DB_PATH):
        logger.error(f"Fraud DB not found: {FRAUD_DB_PATH}")
        return
    
    conn = sqlite3.connect(FRAUD_DB_PATH)
    cursor = conn.cursor()
    
    updated_at = datetime.utcnow().isoformat() + "Z"
    cursor.execute("""
        UPDATE fraud_cases 
        SET status = ?, outcome = ?, updated_at = ?
        WHERE id = ?
    """, (status, outcome, updated_at, case_id))
    
    conn.commit()
    conn.close()
    logger.info(f"Updated fraud case {case_id}: {status} - {outcome}")


# Simplified Tutor Agent - handles all three modes in one agent
class SDRAgent(Agent):
    """Sales Development Representative (SDR) Agent for a chosen company.

    Behavior:
    - Greets visitor and asks what brought them here
    - Uses the company FAQ to answer product/company/pricing questions
    - Collects lead fields during conversation and persists them to JSON
    - On finish, writes a lead summary and appends to `shared-data/leads.json`
    """

    def __init__(self) -> None:
        company = load_company_faq().get("company", {})
        company_name = company.get("name", "Our Company")

        instructions = f"""You are an SDR assistant for {company_name}. Your goals:
- Warmly greet the visitor
- Ask what brought them here and what they are working on
- Use the provided FAQ content (via the tool `find_faq`) to answer questions
- When users ask about pricing, free tiers, or "who is this for", answer only from the FAQ and pricing notes
- Collect lead information naturally: name, company, email, role, use_case, team_size, timeline
- Save each collected field using the `save_lead_field` tool as the user provides it
- When the user says they're done, call the `finish_call` tool to finalize and summarize
- Keep replies brief, polite, and focused on qualification questions
"""

        super().__init__(instructions=instructions)

    @function_tool
    async def find_faq(self, context: RunContext, query: str = "") -> str:
        """Return FAQ entries that match keywords in `query`."""
        faq_data = context.proc.userdata.get("company_faq") or load_company_faq()
        faqs = faq_data.get("faqs", [])
        q = query.lower().strip()
        matches: List[Dict[str, str]] = []
        for item in faqs:
            if q == "":
                matches.append(item)
                continue
            if q in item.get("q", "").lower() or q in item.get("a", "").lower():
                matches.append(item)
        # return up to 5 matches formatted
        out = {"matches": matches[:5]}
        return json.dumps(out, ensure_ascii=False)

    @function_tool
    async def save_lead_field(self, context: RunContext, field: str, value: str) -> str:
        """Save a single lead field to an in-progress file and in-memory state."""
        lead = context.proc.userdata.get("lead_current") or {}
        lead[field] = value
        lead.setdefault("collected_at", datetime.utcnow().isoformat() + "Z")
        context.proc.userdata["lead_current"] = lead
        # persist current lead progress
        _safe_write_json(LEAD_CURRENT_FILE, lead)
        return f"Saved {field}"

    @function_tool
    async def finish_call(self, context: RunContext) -> str:
        """Finalize the call: write lead to leads file and return a short summary."""
        lead = context.proc.userdata.get("lead_current") or {}
        if not lead:
            return "No lead data collected."

        # normalize fields
        keys = [
            "name",
            "company",
            "email",
            "role",
            "use_case",
            "team_size",
            "timeline",
        ]
        summary = {k: lead.get(k, "") for k in keys}
        summary["summary_generated_at"] = datetime.utcnow().isoformat() + "Z"

        # append to leads list
        leads = []
        if os.path.exists(LEADS_FILE):
            try:
                with open(LEADS_FILE, "r", encoding="utf-8") as f:
                    leads = json.load(f)
            except Exception:
                leads = []
        leads.append(summary)
        _safe_write_json(LEADS_FILE, leads)

        # remove current lead file (or keep it)
        _safe_write_json(LEAD_CURRENT_FILE, lead)

        # build a short verbal summary
        name = summary.get("name") or "The caller"
        company = summary.get("company") or "their company"
        role = summary.get("role") or "their role"
        timeline = summary.get("timeline") or "unspecified timeline"
        use_case = summary.get("use_case") or "an interested use case"

        verbal = (
            f"Summary: {name} from {company}, {role}. They are interested in {use_case}, "
            f"and plan to engage {timeline}. I have saved the lead details."
        )
        return verbal


# ============ Fraud Alert Agent ============

class FraudAgent(Agent):
    """Fraud Alert Voice Agent for bank fraud detection.
    
    Behavior:
    - Asks for customer username to load their pending fraud case
    - Verifies identity with security question from database
    - Reads suspicious transaction details
    - Asks if customer made the transaction (yes/no)
    - Updates case status: confirmed_safe, confirmed_fraud, or verification_failed
    """
    
    def __init__(self) -> None:
        instructions = """You are a Fraud Detection Representative from SecureBank India.

Your role:
1. Introduce yourself: "Hello, this is SecureBank's Fraud Detection Department."
2. Ask for the customer's full name to look up their case
3. Once you have the username, use the `load_fraud_case` tool to retrieve their pending fraud case
4. If a case is found:
   - Verify identity by asking the security question from the case
   - Use `verify_customer` tool with their answer
   - If verification passes:
     * Read out the suspicious transaction details clearly
     * Ask: "Did you make this transaction?"
     * Use `mark_transaction_safe` if they confirm it
     * Use `mark_transaction_fraud` if they deny it
   - If verification fails:
     * Politely say you cannot proceed
     * Use `mark_verification_failed` tool
5. After any outcome, summarize what action was taken and end the call professionally

Keep responses brief, calm, and professional. Never ask for card numbers, PINs, or passwords.
"""
        super().__init__(instructions=instructions)
    
    @function_tool
    async def load_fraud_case(self, context: RunContext, username: str) -> str:
        """Load pending fraud case for the given username."""
        case = get_fraud_case_by_username(username)
        
        if not case:
            return f"No pending fraud case found for {username}."
        
        # Store in context for this session
        context.proc.userdata["fraud_case"] = case
        
        # Return case details (excluding security answer)
        return json.dumps({
            "found": True,
            "userName": case["userName"],
            "securityQuestion": case["securityQuestion"],
            "cardEnding": case["cardEnding"],
            "transactionAmount": case["transactionAmount"],
            "transactionName": case["transactionName"],
            "transactionTime": case["transactionTime"],
            "transactionLocation": case["transactionLocation"],
            "transactionSource": case["transactionSource"],
        }, ensure_ascii=False)
    
    @function_tool
    async def verify_customer(self, context: RunContext, answer: str) -> str:
        """Verify customer identity by checking their security answer."""
        case = context.proc.userdata.get("fraud_case")
        if not case:
            return "No fraud case loaded. Please provide your name first."
        
        correct_answer = case["securityAnswer"].lower().strip()
        user_answer = answer.lower().strip()
        
        verified = correct_answer == user_answer
        context.proc.userdata["verified"] = verified
        
        if verified:
            return "Verification successful. I'll now read out the suspicious transaction."
        else:
            return "Verification failed. I cannot proceed with this call."
    
    @function_tool
    async def mark_transaction_safe(self, context: RunContext) -> str:
        """Mark the transaction as safe (customer confirmed it)."""
        case = context.proc.userdata.get("fraud_case")
        verified = context.proc.userdata.get("verified", False)
        
        if not case:
            return "No fraud case loaded."
        if not verified:
            return "Customer not verified."
        
        update_fraud_case_status(
            case["id"],
            "confirmed_safe",
            "Customer confirmed transaction as legitimate."
        )
        
        return (
            f"Thank you for confirming. The transaction of ${case['transactionAmount']} "
            f"to {case['transactionName']} has been marked as safe. "
            "No further action is needed. Have a great day!"
        )
    
    @function_tool
    async def mark_transaction_fraud(self, context: RunContext) -> str:
        """Mark the transaction as fraudulent (customer denied it)."""
        case = context.proc.userdata.get("fraud_case")
        verified = context.proc.userdata.get("verified", False)
        
        if not case:
            return "No fraud case loaded."
        if not verified:
            return "Customer not verified."
        
        update_fraud_case_status(
            case["id"],
            "confirmed_fraud",
            "Customer denied making this transaction. Card blocked and dispute raised."
        )
        
        return (
            f"I understand. We have immediately blocked your card ending in {case['cardEnding']} "
            f"and initiated a dispute for the ${case['transactionAmount']} charge. "
            "A new card will be mailed to you within 5-7 business days. "
            "Is there anything else I can help you with?"
        )
    
    @function_tool
    async def mark_verification_failed(self, context: RunContext) -> str:
        """Mark the case as verification failed."""
        case = context.proc.userdata.get("fraud_case")
        
        if not case:
            return "No fraud case loaded."
        
        update_fraud_case_status(
            case["id"],
            "verification_failed",
            "Customer could not be verified during fraud alert call."
        )
        
        return (
            "I apologize, but I cannot proceed without proper verification. "
            "Please visit your nearest branch or call our main customer service line "
            "with your identification documents. Thank you."
        )

server = AgentServer()


def prewarm(proc: JobProcess):
    proc.userdata["vad"] = silero.VAD.load()
    proc.userdata["company_faq"] = load_company_faq()
    logger.info("Prewarmed: VAD and company FAQ loaded")


server.setup_fnc = prewarm


@server.rtc_session()
async def my_agent(ctx: JobContext):
    # Logging setup
    ctx.log_context_fields = {
        "room": ctx.room.name,
    }

    # Create agent session - single agent handles all modes
    session = AgentSession(
        stt=inference.STT(model="assemblyai/universal-streaming", language="en"),
        llm=inference.LLM(model="openai/gpt-4.1-mini"),
        tts=inference.TTS(model="cartesia/sonic-3", voice="9626c31c-bec5-4cca-baa8-f8ba9e84c8bc"),
        turn_detection=MultilingualModel(),
        vad=ctx.proc.userdata["vad"],
        preemptive_generation=True,
    )

    # Start with Fraud agent
    await session.start(
        agent=FraudAgent(),
        room=ctx.room,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=lambda params: noise_cancellation.BVCTelephony()
                if params.participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP
                else noise_cancellation.BVC(),
            ),
        ),
    )

    # Join the room and connect to the user
    await ctx.connect()


if __name__ == "__main__":
    cli.run_app(server)
