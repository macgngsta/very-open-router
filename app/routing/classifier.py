"""Complexity classifier for routing decisions."""
import httpx
import logging
from typing import Tuple

from app.models.canonical import CanonicalRequest
from app.config import settings

logger = logging.getLogger(__name__)


# Keywords that suggest high complexity tasks
HIGH_COMPLEXITY_KEYWORDS = [
    "analyze", "research", "explain in detail", "comprehensive",
    "compare and contrast", "evaluate", "critique", "complex",
    "sophisticated", "advanced", "in-depth", "thorough analysis"
]

# Keywords that suggest low complexity tasks
LOW_COMPLEXITY_KEYWORDS = [
    "summarize", "list", "simple", "quick", "briefly",
    "yes or no", "true or false", "extract", "count",
    "translate", "rewrite", "format"
]


def estimate_tokens(text: str) -> int:
    """Estimate token count using character-based heuristic."""
    return len(text) // 4


async def classify_with_heuristics(request: CanonicalRequest) -> Tuple[str, float]:
    """
    Stage A: Use heuristics to classify request complexity.

    Returns:
        Tuple of (tier, confidence) where tier is "low", "mid", or "high"
        and confidence is 0.0-1.0
    """
    # Calculate total tokens (rough estimate)
    total_chars = sum(len(msg.content) for msg in request.messages)
    if request.system:
        total_chars += len(request.system)

    estimated_tokens = estimate_tokens(str(total_chars))

    # Count messages
    num_messages = len(request.messages)

    # Check if tools are requested
    has_tools = request.tools is not None and len(request.tools) > 0

    # Combine all text for keyword analysis
    all_text = " ".join(msg.content.lower() for msg in request.messages)
    if request.system:
        all_text += " " + request.system.lower()

    # Count keyword matches
    high_keywords = sum(1 for kw in HIGH_COMPLEXITY_KEYWORDS if kw in all_text)
    low_keywords = sum(1 for kw in LOW_COMPLEXITY_KEYWORDS if kw in all_text)

    # Heuristic scoring
    score = 0
    confidence = 0.5  # Default medium confidence

    # Token-based scoring
    if estimated_tokens < 200:
        score -= 2
        confidence = max(confidence, 0.7)
    elif estimated_tokens < 1000:
        score += 0
    elif estimated_tokens < 4000:
        score += 1
    else:
        score += 2
        confidence = max(confidence, 0.7)

    # Message count scoring
    if num_messages <= 2:
        score -= 1
    elif num_messages <= 5:
        score += 0
    else:
        score += 1

    # Tool usage
    if has_tools:
        score += 2
        confidence = max(confidence, 0.8)

    # Keyword analysis
    if high_keywords > 2:
        score += 2
        confidence = max(confidence, 0.7)
    elif low_keywords > 2:
        score -= 2
        confidence = max(confidence, 0.7)

    # Determine tier from score
    if score <= -2:
        tier = "low"
        confidence = max(confidence, 0.6)
    elif score <= 2:
        tier = "mid"
        confidence = min(confidence, 0.6)  # Less confident about mid
    else:
        tier = "high"
        confidence = max(confidence, 0.6)

    logger.debug(
        f"Heuristic classification: tier={tier}, confidence={confidence:.2f}, "
        f"tokens={estimated_tokens}, messages={num_messages}, tools={has_tools}, "
        f"high_kw={high_keywords}, low_kw={low_keywords}"
    )

    return tier, confidence


async def classify_with_ollama(request: CanonicalRequest) -> Tuple[str, float]:
    """
    Stage B: Use Ollama to classify request complexity for uncertain cases.

    Returns:
        Tuple of (tier, confidence)
    """
    if not settings.classifier_enabled or not settings.ollama_base_url:
        return "mid", 0.0  # Fallback

    try:
        # Prepare classification prompt
        conversation = "\n".join([
            f"{msg.role}: {msg.content}" for msg in request.messages
        ])

        prompt = f"""Classify the following conversation based on task complexity.
Respond with ONLY one word: LOW, MID, or HIGH.

LOW: Simple tasks (summaries, lists, basic questions, formatting)
MID: Standard tasks (explanations, basic analysis, code writing)
HIGH: Complex tasks (research, detailed analysis, architecture, evaluation)

Conversation:
{conversation[:2000]}

Classification:"""

        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                f"{settings.ollama_base_url}/api/generate",
                json={
                    "model": settings.classifier_model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.1,
                        "num_predict": 10
                    }
                }
            )

            if response.status_code == 200:
                data = response.json()
                classification = data.get("response", "").strip().upper()

                if "LOW" in classification:
                    return "low", 0.8
                elif "HIGH" in classification:
                    return "high", 0.8
                else:
                    return "mid", 0.8
            else:
                logger.warning(f"Ollama classification failed: {response.status_code}")
                return "mid", 0.0

    except Exception as e:
        logger.warning(f"Ollama classification error: {e}")
        return "mid", 0.0


async def classify_request(request: CanonicalRequest) -> Tuple[str, float]:
    """
    Classify request complexity to determine routing tier.

    Two-stage approach:
    1. Heuristics (fast, always runs)
    2. Ollama (only if heuristics are uncertain)

    Returns:
        Tuple of (tier, confidence)
    """
    # Stage A: Heuristics
    tier, confidence = await classify_with_heuristics(request)

    # If we're uncertain, try Ollama
    if confidence < 0.7 and settings.classifier_enabled:
        logger.debug("Low confidence, trying Ollama classifier")
        ollama_tier, ollama_confidence = await classify_with_ollama(request)

        # Use Ollama result if it's confident
        if ollama_confidence > confidence:
            logger.info(f"Ollama override: {tier} -> {ollama_tier}")
            tier = ollama_tier
            confidence = ollama_confidence

    logger.info(f"Final classification: tier={tier}, confidence={confidence:.2f}")
    return tier, confidence
