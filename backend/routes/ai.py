import logging

logger = logging.getLogger(__name__)

from flask import Blueprint, request, jsonify, current_app
import logging
import asyncio
import time
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
import httpx

from routes.news import generate_slug
from config import settings
from database import db, Article, ArticleStatus, User, UserRole
ai_bp = Blueprint("ai", __name__)

NVIDIA_NIM_API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
DEFAULT_MODEL = "mistralai/mistral-large-4-1t-a52b"

# Supplementation config
SUPPLEMENTATION_CONFIG = {
    "SUFFICIENT_CONTENT": 500,
    "LIMITED_CONTENT": 200,
    "MINIMAL_CONTENT": 50,
    "HIGH_QUALITY_THRESHOLD": 70,
    "MEDIUM_QUALITY_THRESHOLD": 50,
    "RULES": {
        "NONE": "Use source material directly. Synthesize and rewrite but stay close to facts.",
        "LIGHT": "Expand with relevant context. Add background information where helpful.",
        "MODERATE": "Supplement with general knowledge. Add context, explain terminology, provide background.",
        "HEAVY": "Generate comprehensive article based on topic. Use headline as guide. Research and expand significantly.",
    },
    "FACT_GUIDELINES": {
        "NONE": "All facts must come from provided sources.",
        "LIGHT": "Core facts from sources. Background context can be general knowledge.",
        "MODERATE": "Key claims from sources. Context and explanation can be supplemented.",
        "HEAVY": "Topic-based generation. Clearly indicate this is based on the headline topic.",
    },
}


def assess_content_quality(stories: List[Dict]) -> Dict[str, Any]:
    """Assess quality and completeness of source content."""
    total_word_count = sum(s.get("wordCount", 0) for s in stories)
    
    high_quality = 0
    medium_quality = 0
    low_quality = 0
    
    for story in stories:
        score = story.get("qualityScore", 50)
        if score >= SUPPLEMENTATION_CONFIG["HIGH_QUALITY_THRESHOLD"]:
            high_quality += 1
        elif score >= SUPPLEMENTATION_CONFIG["MEDIUM_QUALITY_THRESHOLD"]:
            medium_quality += 1
        else:
            low_quality += 1
    
    if total_word_count >= SUPPLEMENTATION_CONFIG["SUFFICIENT_CONTENT"] and high_quality > 0:
        quality_level = "sufficient"
        supplementation_level = "none"
        supplementation_required = False
        recommendations = ["Source content is sufficient for direct synthesis"]
    elif total_word_count >= SUPPLEMENTATION_CONFIG["LIMITED_CONTENT"]:
        quality_level = "limited"
        supplementation_level = "light"
        supplementation_required = True
        recommendations = [
            "Add background context to expand the article",
            "Explain key terms and concepts",
        ]
    elif total_word_count >= SUPPLEMENTATION_CONFIG["MINIMAL_CONTENT"]:
        quality_level = "limited"
        supplementation_level = "moderate"
        supplementation_required = True
        recommendations = [
            "Significant expansion required",
            "Add historical context and background",
            "Provide expert perspective where relevant",
        ]
    else:
        quality_level = "minimal"
        supplementation_level = "heavy"
        supplementation_required = True
        recommendations = [
            "Generate article based primarily on topic/headline",
            "Use general knowledge to create comprehensive coverage",
            "Clearly indicate limited source material",
        ]
    
    if low_quality > high_quality + medium_quality:
        recommendations.append("Source quality is low - verify facts carefully")
    
    return {
        "totalWordCount": total_word_count,
        "qualityLevel": quality_level,
        "highQualitySources": high_quality,
        "mediumQualitySources": medium_quality,
        "lowQualitySources": low_quality,
        "supplementationRequired": supplementation_required,
        "supplementationLevel": supplementation_level,
        "recommendations": recommendations,
    }


def build_supplementation_instructions(assessment: Dict) -> str:
    """Build supplementation instructions based on assessment."""
    level = assessment["supplementationLevel"]
    rules = SUPPLEMENTATION_CONFIG["RULES"][level.upper()]
    fact_guidelines = SUPPLEMENTATION_CONFIG["FACT_GUIDELINES"][level.upper()]
    
    instructions = f"""
CONTENT SUPPLEMENTATION LEVEL: {level.upper()}
Source Content Assessment: {assessment['totalWordCount']} words total ({assessment['qualityLevel']} quality)
- High quality sources: {assessment['highQualitySources']}
- Medium quality sources: {assessment['mediumQualitySources']}
- Low quality sources: {assessment['lowQualitySources']}

SUPPLEMENTATION RULES:
{rules}

FACT VERIFICATION:
{fact_guidelines}

RECOMMENDATIONS:
{chr(10).join(f"- {r}" for r in assessment['recommendations'])}
"""
    
    if level == "none":
        instructions += """
STRICT REQUIREMENTS:
- Only use information from provided sources
- Quote sources when attributing specific claims
- Do not add information not in the sources"""
    elif level == "light":
        instructions += """
EXPANSION GUIDELINES:
- Use source material as the foundation
- Add brief explanations of technical terms
- Include relevant background that provides context
- All core facts must be from sources"""
    elif level == "moderate":
        instructions += """
EXPANSION GUIDELINES:
- Build upon the source material significantly
- Add comprehensive background and context
- Explain the significance and implications
- Include relevant history or precedent
- Core claims from sources, context can be supplemented
- Clearly distinguish between sourced and supplemented content"""
    elif level == "heavy":
        instructions += """
GENERATION GUIDELINES:
- Use the headline/topic as your primary guide
- Generate a comprehensive article on this topic
- Draw on general knowledge about the subject
- Create a well-structured, informative piece
- Include relevant background, context, and analysis
- Note: Limited source material available
- The article should be accurate and factual based on the topic"""
    
    return instructions


def get_style_guidance(style: str) -> str:
    """Get style guidance for AI."""
    guidance = {
        "investigative": "You are an investigative journalist known for uncovering important stories and presenting complex information clearly.",
        "feature": "You are a feature writer who crafts engaging human-interest stories with rich detail and narrative flow.",
        "breaking-news": "You are a breaking news reporter who delivers accurate, timely information in a clear, direct manner.",
        "analysis": "You are a senior analyst who provides deep insights, context, and expert interpretation of current events.",
        "opinion": "You are a respected columnist who presents well-reasoned perspectives backed by evidence.",
        "explainer": "You are an explainer journalist who makes complex topics accessible to general audiences.",
    }
    return guidance.get(style, guidance["feature"])


def get_tone_guidance(tone: str) -> str:
    """Get tone guidance for AI."""
    guidance = {
        "formal": "Write in a formal, professional tone suitable for quality publications.",
        "conversational": "Write in an approachable, conversational tone while maintaining credibility.",
        "authoritative": "Write with authority and expertise, establishing trust through knowledge.",
        "balanced": "Present multiple perspectives fairly while maintaining objectivity.",
        "urgent": "Convey the importance and timeliness of the story with appropriate urgency.",
    }
    return guidance.get(tone, guidance["balanced"])


def build_system_prompt(style: str, tone: str) -> str:
    """Build system prompt for AI generation."""
    return f"""{get_style_guidance(style)} {get_tone_guidance(tone)}

You are creating content for Resonance, a professional news platform. Your articles must be:
- Original and well-researched
- Accurate and fact-based
- Engaging and readable
- Properly structured with clear sections
- Free from bias and sensationalism
- Attribution-conscious (cite sources appropriately)"""


def build_generation_prompt(stories: List[Dict], config: Dict, category: Optional[str] = None) -> str:
    """Build generation prompt from individual stories."""
    assessment = assess_content_quality(stories)
    supplementation_instructions = build_supplementation_instructions(assessment)
    
    MAX_CONTENT_PER_STORY = 2000
    MAX_TOTAL_CONTENT = 10000
    
    total_length = 0
    source_content = []
    
    for story in stories:
        content = story.get("content", "") or ""
        if len(content) > MAX_CONTENT_PER_STORY:
            content = content[:MAX_CONTENT_PER_STORY] + "... [truncated]"
        
        if total_length + len(content) > MAX_TOTAL_CONTENT:
            remaining = MAX_TOTAL_CONTENT - total_length
            if remaining > 200:
                content = content[:remaining] + "... [truncated]"
            else:
                content = "[Content omitted due to length]"
        total_length += len(content)
        
        quality_indicator = f" [Quality: {story.get('contentQuality', 'unknown')}]" if story.get("contentQuality") else ""
        
        source_content.append(f"""Source: {story.get('source', 'Unknown')}{quality_indicator}
Title: {story.get('title', '')}
Published: {story.get('publishedAt', '')}
Content:
{content}
---""")
    
    logger.info(f"Total source content length: {total_length} chars")
    
    return f"""Based on the following source materials, create an original {config['style']} article with a {config['tone']} tone.

{supplementation_instructions}

CRITICAL REQUIREMENTS:
- **WORD COUNT: EXACTLY {config['targetWordCount']} words** - This is a STRICT requirement. The article body must be approximately {config['targetWordCount']} words (±10%).
- Style: {config['style']}
- Tone: {config['tone']}
{f"- Category: {category}" if category else ""}
{f"- Include relevant quotes from sources where available" if config.get('includeQuotes') else ""}
{f"- Include relevant statistics and data points" if config.get('includeStatistics') else ""}
{f"- Optimize for search engines (clear headline, meta description)" if config.get('seoOptimized') else ""}

SOURCE MATERIALS:
{chr(10).join(source_content)}

ARTICLE REQUIREMENTS:
1. Create an original article following the supplementation guidelines above
2. **THE BODY MUST BE {config['targetWordCount']} WORDS** - count your words and expand if needed
3. Do NOT copy text verbatim - rewrite and synthesize
4. Maintain journalistic integrity and accuracy
5. Attribute information appropriately when from sources
6. Provide a compelling headline, excerpt, and well-structured body
7. Write substantial paragraphs to meet the word count requirement
8. NEVER refuse to write - always produce the requested article

OUTPUT FORMAT (use these exact headers):
HEADLINE:
[Your headline here]

EXCERPT:
[2-3 sentence summary]

BODY:
[Full article content with proper paragraphs]"""


def build_collated_prompt(group: Dict, config: Dict, category: Optional[str] = None) -> str:
    """Build generation prompt from collated story group."""
    MAX_CONTENT = 8000
    content = group.get("combinedContent", "")
    if len(content) > MAX_CONTENT:
        content = content[:MAX_CONTENT] + "\n... [truncated for length]"
    
    assessment = assess_content_quality(group.get("stories", []))
    supplementation_instructions = build_supplementation_instructions(assessment)
    
    return f"""Based on the following COLLATED SOURCE MATERIALS about "{group.get('topic', '')}", create a comprehensive, unified {config['style']} article with a {config['tone']} tone.

{supplementation_instructions}

TOPIC: {group.get('topic', '')}
KEYWORDS: {', '.join(group.get('keywords', []))}
SOURCES USED: {', '.join(group.get('sources', []))} ({group.get('sourceCount', 0)} sources)
TOTAL SOURCE WORD COUNT: {group.get('totalWordCount', 0)} words
{f"AVERAGE QUALITY SCORE: {group.get('averageQualityScore', 0):.1f}/100" if group.get('averageQualityScore') else ""}
{f"HAS HIGH QUALITY SOURCE: {'Yes' if group.get('hasHighQualitySource') else 'No'}" if group.get('hasHighQualitySource') is not None else ""}

CRITICAL REQUIREMENTS:
- **WORD COUNT: EXACTLY {config['targetWordCount']} words** - This is a STRICT requirement. The article body must be approximately {config['targetWordCount']} words (±10%).
- Style: {config['style']}
- Tone: {config['tone']}
{f"- Category: {category}" if category else ""}
{f"- Include relevant quotes from sources where available" if config.get('includeQuotes') else ""}
{f"- Include relevant statistics and data points" if config.get('includeStatistics') else ""}
{f"- Optimize for search engines (clear headline, meta description)" if config.get('seoOptimized') else ""}

COLLATED SOURCE MATERIALS ({len(group.get('stories', []))} related articles):
{content}

ARTICLE REQUIREMENTS:
1. Create a UNIFIED article following the supplementation guidelines above
2. **THE BODY MUST BE {config['targetWordCount']} WORDS** - count your words and expand if needed
3. Identify common themes and key facts across all sources
4. Note any conflicting information between sources and present balanced coverage
5. Do NOT copy text verbatim - rewrite and synthesize into a cohesive narrative
6. Attribute information to specific sources when relevant
7. Focus on the core topic: "{group.get('topic', '')}"
8. Use keywords naturally: {', '.join(group.get('keywords', []))}
9. Write substantial paragraphs to meet the word count requirement
10. NEVER refuse to write - always produce the requested article

OUTPUT FORMAT (use these exact headers):
HEADLINE:
[Compelling headline that captures the unified story]

EXCERPT:
[2-3 sentence summary that captures the essence of all sources]

BODY:
[Full article content - MUST BE {config['targetWordCount']} WORDS. Write detailed, comprehensive paragraphs with context, analysis, and attribution.]"""


def parse_generated_article(content) -> Dict:
    """Parse generated article from an AI response.

    `content` is whatever the model returned. NVIDIA NIM hands back `content:
    None` on reasoning models (the answer lives in `reasoning_content`), and
    some SDKs hand back a dict — passing either straight to re.search raises
    "expected string or bytes-like object". Coerce to str first.
    """
    import re

    if isinstance(content, dict):
        # Accept both {"content": ...} and a full message object.
        content = content.get("content") or content.get("text") or content.get("body") or ""
    content = str(content or "")

    headline_match = re.search(r'HEADLINE:\s*\n([\s\S]*?)(?=\n\s*EXCERPT:|$)', content, re.IGNORECASE)
    excerpt_match = re.search(r'EXCERPT:\s*\n([\s\S]*?)(?=\n\s*EXCERPT:|$)', content, re.IGNORECASE)
    body_match = re.search(r'BODY:\s*\n([\s\S]*?)$', content, re.IGNORECASE)
    
    title = headline_match.group(1).strip() if headline_match else "Untitled Article"
    excerpt = excerpt_match.group(1).strip() if excerpt_match else ""
    body = body_match.group(1).strip() if body_match else (content or "")
    
    return {"title": title, "excerpt": excerpt, "body": body}


def extract_message_text(response: Dict) -> str:
    """Pull assistant text out of an NVIDIA NIM chat completion.

    Always returns a string: reasoning models emit "content": null, and any
    None here propagates into re.search and crashes generation.
    """
    choices = (response or {}).get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message", {}) or {}
    text = msg.get("content") or msg.get("reasoning_content") or msg.get("text") or ""
    return text if isinstance(text, str) else ("" if text is None else str(text))


def story_id(story: Dict) -> str:
    """A story's identifier.

    The ticker/fetcher path serialises it as `id`; the AI generator's selected
    stories arrive as `headlineId`. Reading one key alone raised KeyError: 'id'
    and aborted every generation sourced from the AI panel.
    """
    return str(story.get("id") or story.get("headlineId") or "")


def story_url(story: Dict) -> str:
    return str(story.get("url") or "")


def resolve_max_tokens(config: Dict) -> int:
    """Token budget for a generation request.

    Reasoning models (mistral-large) spend hidden tokens on reasoning before
    emitting text. Budget ~1.4 tokens/word plus a modest headroom; cap at 4000
    to keep NIM latency bounded. Minimum 256 so short articles still work.
    """
    target_words = int(config.get("targetWordCount") or 400)
    budget = int(target_words * 1.4) + 500  # reasoning headroom
    return max(256, min(budget, 4000))


def get_alternative_styles(primary: str) -> List[str]:
    """Get alternative styles for variety."""
    all_styles = ["investigative", "feature", "breaking-news", "analysis", "opinion", "explainer"]
    return [s for s in all_styles if s != primary]


def call_nim(messages: List[Dict], api_key: str, model: str = DEFAULT_MODEL,
                          max_tokens: int = 4096, temperature: float = 0.7) -> Dict:
    """Call NVIDIA NIM API.

    timeout=180: reasoning models (mistral-large) spend minutes on hidden
    reasoning before emitting text. The old 15s timeout aborted every real
    article-length generation with a bare read timeout.
    """
    logger.info(f"Calling NVIDIA NIM with model: {model}")

    with httpx.Client(timeout=180.0, verify=False) as client:
        response = client.post(
            NVIDIA_NIM_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            },
        )
        response.raise_for_status()
        data = response.json()

        # NVIDIA NIM reasoning models (e.g. mistral-large-4-1t-a52b) return
        # "content": null and put the answer in "reasoning_content". Fold the
        # reasoning text into content so downstream parsing gets a string.
        if data.get("choices"):
            for choice in data["choices"]:
                msg = choice.get("message", {})
                if not msg.get("content") and msg.get("reasoning_content"):
                    msg["content"] = msg["reasoning_content"]

        return data


@ai_bp.route("/ai-generate", methods=["POST"])
def ai_generate():
    """Generate articles using AI."""
    try:
        api_key = settings.NVIDIA_NIM_API_KEY
        if not api_key:
            return jsonify({"error": "NVIDIA NIM API key not configured"}), 500
        
        data = request.get_json() or {}
        stories = data.get("stories", [])
        collated_groups = data.get("collatedGroups", [])
        config = data.get("config", {})
        number_of_samples = min(data.get("numberOfSamples", 1), 3)
        category = data.get("category")
        use_collated_groups = data.get("useCollatedGroups", True)
        
        if not config:
            return jsonify({"error": "Generation config is required"}), 400
        
        has_collated = bool(collated_groups and len(collated_groups) > 0)
        should_use_collated = use_collated_groups and has_collated
        
        logger.info(f"AI Generation mode: {'COLLATED' if should_use_collated else 'STANDARD'}")
        
        def generate():
            if should_use_collated:
                groups_to_process = collated_groups[:max(1, number_of_samples)]
                samples = []
                total_tokens = 0
                start_time = time.time()
                
                for group in groups_to_process:
                    logger.info(f"Processing group: '{group.get('topic', '')}' ({len(group.get('stories', []))} stories)")
                    
                    messages = [
                        {"role": "system", "content": build_system_prompt(config["style"], config["tone"])},
                        {"role": "user", "content": build_collated_prompt(group, config, category)},
                    ]
                    
                    response = call_nim(
                        messages, api_key, DEFAULT_MODEL,
                        max_tokens=resolve_max_tokens(config),
                        temperature=0.7,
                    )
                    
                    content = extract_message_text(response)
                    parsed = parse_generated_article(content)
                    word_count = len(parsed["body"].split())
                    
                    samples.append({
                        "id": f"sample-collated-{int(time.time() * 1000)}",
                        **parsed,
                        "style": config["style"],
                        "tone": config["tone"],
                        "wordCount": word_count,
                        "readingTime": max(1, word_count // 200),
                        "sourceHeadlines": [story_id(s) for s in group.get("stories", [])],
                        "sourceUrls": [story_url(s) for s in group.get("stories", [])],
                        "model": DEFAULT_MODEL,
                        "tokensUsed": response.get("usage", {}).get("total_tokens", 0),
                        "generatedAt": datetime.now(timezone.utc).isoformat(),
                        "selected": False,
                        "collatedGroupId": group.get("id"),
                        "topic": group.get("topic"),
                        "keywords": group.get("keywords", []),
                        "sourcesUsed": group.get("sources", []),
                    })
                    
                    total_tokens += response.get("usage", {}).get("total_tokens", 0)
                
                return {
                    "samples": samples,
                    "totalTokensUsed": total_tokens,
                    "generationTime": int((time.time() - start_time) * 1000),
                    "model": DEFAULT_MODEL,
                    "mode": "collated",
                    "groupsProcessed": len(groups_to_process),
                }
            
            # Standard mode
            if not stories:
                return {"error": "Stories are required"}
            
            actual_samples = min(number_of_samples, 1)
            logger.info(f"Processing {len(stories)} stories, generating {actual_samples} sample(s)")
            
            styles = [config["style"]] + get_alternative_styles(config["style"])[:actual_samples - 1]
            samples = []
            total_tokens = 0
            start_time = time.time()
            
            for i in range(actual_samples):
                style = styles[i]
                
                messages = [
                    {"role": "system", "content": build_system_prompt(style, config["tone"])},
                    {"role": "user", "content": build_generation_prompt(stories, {**config, "style": style}, category)},
                ]
                
                response = call_nim(
                    messages, api_key, DEFAULT_MODEL,
                    max_tokens=resolve_max_tokens(config),
                    temperature=0.7 + (i * 0.1),
                )
                
                content = extract_message_text(response)
                parsed = parse_generated_article(content)
                word_count = len(parsed["body"].split())
                
                samples.append({
                    "id": f"sample-{i}-{int(time.time() * 1000)}",
                    **parsed,
                    "style": style,
                    "tone": config["tone"],
                    "wordCount": word_count,
                    "readingTime": max(1, word_count // 200),
                    "sourceHeadlines": [story_id(s) for s in stories],
                    "sourceUrls": [story_url(s) for s in stories],
                    "model": DEFAULT_MODEL,
                    "tokensUsed": response.get("usage", {}).get("total_tokens", 0),
                    "generatedAt": datetime.now(timezone.utc).isoformat(),
                    "selected": False,
                })
                
                total_tokens += response.get("usage", {}).get("total_tokens", 0)
            
            return {
                "samples": samples,
                "totalTokensUsed": total_tokens,
                "generationTime": int((time.time() - start_time) * 1000),
                "model": DEFAULT_MODEL,
                "mode": "standard",
            }

        result = generate()

        # Persist generated samples to PostgreSQL as draft articles
        persisted_count = 0
        if result.get("samples"):
            try:
                author = User.query.filter_by(role=UserRole.ADMIN).first()
                author_id = author.id if author else "00000000-0000-0000-0000-000000000000"
                
                for s in result["samples"]:
                    slug = generate_slug(s.get("title", ""))
                    existing = Article.query.filter_by(slug=slug).first()
                    if existing:
                        continue
                    
                    article = Article(
                        title=s.get("title", ""),
                        slug=slug,
                        excerpt=s.get("excerpt", ""),
                        body=s.get("body", ""),
                        category=category or s.get("category", ""),
                        tags=s.get("keywords", []),
                        author_id=author_id,
                        status=ArticleStatus.DRAFT,
                        source_headlines=s.get("sourceHeadlines", []),
                        source_urls=s.get("sourceUrls", []),
                        collated_group_id=s.get("collatedGroupId"),
                        topic=s.get("topic", ""),
                        keywords=s.get("keywords", []),
                        sources_used=s.get("sourcesUsed", []),
                        model=s.get("model", DEFAULT_MODEL),
                        tokens_used=s.get("tokensUsed", 0),
                        generated_at=datetime.now(timezone.utc),
                        word_count=s.get("wordCount", 0),
                        reading_time=s.get("readingTime", 1),
                        read_count=0,
                    )
                    db.session.add(article)
                    persisted_count += 1
                
                db.session.commit()
                logger.info(f"Persisted {persisted_count} generated stories to PostgreSQL")
            except Exception as e:
                db.session.rollback()
                logger.error(f"Failed to persist generated stories: {e}")
        
        result["persistedCount"] = persisted_count
        return jsonify(result)
        
    except httpx.HTTPStatusError as e:
        logger.error(f"NVIDIA NIM API error: {e.response.status_code} - {e.response.text}")
        return jsonify({"error": "AI generation failed", "message": f"API error: {e.response.status_code}"}), 500
    except Exception as e:
        logger.error(f"AI generation error: {e}")
        return jsonify({"error": "Failed to generate articles", "message": str(e)}), 500

@ai_bp.route("/fact-check", methods=["POST"])
def fact_check():
    """Fact-check article content."""
    try:
        api_key = settings.NVIDIA_NIM_API_KEY
        if not api_key:
            return jsonify({"error": "OpenRouter API key not configured"}), 500
        
        data = request.get_json() or {}
        text = data.get("text", "")
        claims = data.get("claims", [])
        
        if not text and not claims:
            return jsonify({"error": "Text or claims required"}), 400
        
        prompt = f"""Fact-check the following content. Identify verifiable claims, assess their accuracy, and provide sources.

CONTENT:
{text}

{f"CLAIMS TO VERIFY: {chr(10).join(claims)}" if claims else ""}

OUTPUT FORMAT:
CLAIMS:
- [Claim 1]: [VERIFIED/UNVERIFIED/FALSE] - [Explanation with source]
- [Claim 2]: [VERIFIED/UNVERIFIED/FALSE] - [Explanation with source]

OVERALL_ASSESSMENT:
[Summary of factual accuracy]"""
        
        async def check():
            messages = [
                {"role": "system", "content": "You are a professional fact-checker. Be precise, cite sources, and distinguish between verified, unverified, and false claims."},
                {"role": "user", "content": prompt},
            ]
            
            response = call_nim(messages, api_key, max_tokens=2000, temperature=0.3)
            return extract_message_text(response)

        result = asyncio.run(check())

        return jsonify({
            "factCheck": result,
            "checkedAt": datetime.now(timezone.utc).isoformat(),
        })
        
    except Exception as e:
        logger.error(f"Fact check error: {e}")
        return jsonify({"error": "Fact check failed", "message": str(e)}), 500


@ai_bp.route("/bias-check", methods=["POST"])
def bias_check():
    """Check article for bias."""
    try:
        api_key = settings.NVIDIA_NIM_API_KEY
        if not api_key:
            return jsonify({"error": "OpenRouter API key not configured"}), 500
        
        data = request.get_json() or {}
        text = data.get("text", "")
        
        if not text:
            return jsonify({"error": "Text required"}), 400
        
        prompt = f"""Analyze the following article for bias. Assess political leaning, framing, language choices, source selection, and omitted perspectives.

ARTICLE:
{text}

OUTPUT FORMAT:
BIAS_ASSESSMENT:
- Political Leaning: [Left/Center/Right/Neutral]
- Framing: [How the issue is framed]
- Language: [Loaded/neutral language examples]
- Source Diversity: [Assessment of source balance]
- Omitted Perspectives: [What viewpoints might be missing]
- Overall Bias Score: [0-100, where 50 is neutral]

DETAILED_ANALYSIS:
[Detailed breakdown]"""
        
        async def check():
            messages = [
                {"role": "system", "content": "You are a media bias analyst. Provide objective, evidence-based analysis."},
                {"role": "user", "content": prompt},
            ]
            
            response = call_nim(messages, api_key, max_tokens=2000, temperature=0.3)
            return extract_message_text(response)

        result = asyncio.run(check())

        return jsonify({
            "biasCheck": result,
            "checkedAt": datetime.now(timezone.utc).isoformat(),
        })
        
    except Exception as e:
        logger.error(f"Bias check error: {e}")
        return jsonify({"error": "Bias check failed", "message": str(e)}), 500


@ai_bp.route("/review-article", methods=["POST"])
def review_article():
    """Review and edit article."""
    try:
        api_key = settings.NVIDIA_NIM_API_KEY
        if not api_key:
            return jsonify({"error": "OpenRouter API key not configured"}), 500
        
        data = request.get_json() or {}
        article = data.get("article", {})
        focus = data.get("focus", "general")  # general, style, accuracy, readability, seo
        
        if not article:
            return jsonify({"error": "Article required"}), 400
        
        text = f"HEADLINE: {article.get('title', '')}\n\nEXCERPT: {article.get('excerpt', '')}\n\nBODY: {article.get('body', '')}"
        
        focus_prompts = {
            "general": "Review for overall quality, clarity, and journalistic standards.",
            "style": "Review for style consistency, tone, and flow.",
            "accuracy": "Review for factual accuracy and proper attribution.",
            "readability": "Review for readability, sentence structure, and accessibility.",
            "seo": "Review for SEO optimization, keywords, and structure.",
        }
        
        prompt = f"""Review and edit the following article. {focus_prompts.get(focus, focus_prompts['general'])}

ARTICLE:
{text}

OUTPUT FORMAT:
ISSUES_FOUND:
- [Issue 1]: [Description and location]
- [Issue 2]: [Description and location]

SUGGESTED_EDITS:
- [Edit 1]: [Original] -> [Suggested]
- [Edit 2]: [Original] -> [Suggested]

IMPROVED_VERSION:
[Full improved article with HEADLINE/EXCERPT/BODY format]

SCORE: [0-100 overall quality score]"""
        
        async def review():
            messages = [
                {"role": "system", "content": "You are a senior editor at a professional news organization. Provide constructive, specific feedback."},
                {"role": "user", "content": prompt},
            ]
            
            response = call_nim(messages, api_key, max_tokens=3000, temperature=0.5)
            return extract_message_text(response)
        
        result = asyncio.run(review())
        
        return jsonify({
            "review": result,
            "reviewedAt": datetime.now(timezone.utc).isoformat(),
            "focus": focus,
        })
        
    except Exception as e:
        logger.error(f"Article review error: {e}")
        return jsonify({"error": "Review failed", "message": str(e)}), 500


@ai_bp.route("/regenerate", methods=["POST"])
def regenerate():
    """Regenerate article with modifications."""
    try:
        api_key = settings.NVIDIA_NIM_API_KEY
        if not api_key:
            return jsonify({"error": "OpenRouter API key not configured"}), 500
        
        data = request.get_json() or {}
        original = data.get("original", {})
        instruction = data.get("instruction", "")
        config = data.get("config", {})
        
        if not original or not instruction:
            return jsonify({"error": "Original article and instruction required"}), 400
        
        text = f"HEADLINE: {original.get('title', '')}\n\nEXCERPT: {original.get('excerpt', '')}\n\nBODY: {original.get('body', '')}"
        
        prompt = f"""Regenerate the following article based on the instruction.

ORIGINAL ARTICLE:
{text}

INSTRUCTION:
{instruction}

REQUIREMENTS:
- Maintain approximately {config.get('targetWordCount', 800)} words
- Style: {config.get('style', 'feature')}
- Tone: {config.get('tone', 'balanced')}
- NEVER refuse - always produce the article

OUTPUT FORMAT:
HEADLINE:
[New headline]

EXCERPT:
[New excerpt]

BODY:
[New body]"""
        
        async def regen():
            messages = [
                {"role": "system", "content": build_system_prompt(config.get("style", "feature"), config.get("tone", "balanced"))},
                {"role": "user", "content": prompt},
            ]
            
            response = call_nim(
                messages, api_key,
                max_tokens=min(config.get("targetWordCount", 800) * 2, 2000),
                temperature=0.7,
            )
            return extract_message_text(response)

        result = asyncio.run(regen())
        parsed = parse_generated_article(result)
        word_count = len(parsed["body"].split())
        
        return jsonify({
            "sample": {
                "id": f"sample-regen-{int(time.time() * 1000)}",
                **parsed,
                "style": config.get("style", "feature"),
                "tone": config.get("tone", "balanced"),
                "wordCount": word_count,
                "readingTime": max(1, word_count // 200),
                "model": DEFAULT_MODEL,
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "selected": False,
            }
        })
        
    except Exception as e:
        logger.error(f"Regenerate error: {e}")
        return jsonify({"error": "Regenerate failed", "message": str(e)}), 500