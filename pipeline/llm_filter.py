import json
import logging
import time
from typing import List, Any, Dict
from google import genai
import config
from pipeline.normalizer import JobListing

logger = logging.getLogger(__name__)

def load_profile() -> Dict[str, Any]:
    try:
        with open(config.PROFILE_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load profile from {config.PROFILE_PATH}: {e}")
        return {}

def build_prompt(jobs: List[JobListing], profile_data: Dict[str, Any]) -> str:
    target_locations = profile_data.get("locations", [])
    
    formatted_jobs = ""
    for i, job in enumerate(jobs):
        formatted_jobs += f"--- JOB {i} ---\nTitle: {job.title}\nCompany: {job.company}\nLocation: {job.location}\nDescription: {job.description}\n\n"

    prompt = f"""You are a job eligibility evaluator for a student job seeker. Evaluate EACH of the following job listings against the candidate profile below. Return a JSON array with one result object per job, in the same order as the input.

CANDIDATE PROFILE:
{json.dumps(profile_data, indent=2)}

EVALUATION RULES:
- Parse each listing regardless of whether it is in German or English.
- REJECT if the job explicitly requires C1, C2, native, or "verhandlungssicher" (business-fluent) German proficiency. If no German level is specified or only basic German is mentioned, assume the candidate can manage.
- REJECT if the job is clearly full-time (Vollzeit / 38-40h per week).
- REJECT if the job requires multiple years of professional work experience.
- REJECT if the location is clearly outside the candidate's commute radius ({target_locations}).
- For eligible jobs, score on two axes:
  * eligibility_score (0.0-1.0): How well the candidate's skills and qualifications match
  * feasibility_score (0.0-1.0): How practical the job is (location, hours, commute, schedule fit)

JOBS TO EVALUATE:
{formatted_jobs}

Respond with ONLY a JSON array (no markdown, no backticks):
[
  {{
    "job_index": 0,
    "eligible": true,
    "rejection_reason": null,
    "eligibility_score": 0.8,
    "feasibility_score": 0.9,
    "summary": "2-3 sentence plain text summary of the role and fit assessment"
  }}
]"""
    return prompt

def evaluate_batch(client: genai.Client, batch: List[JobListing], profile_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    prompt = build_prompt(batch, profile_data)
    try:
        response = client.models.generate_content(
            model=config.LLM_MODEL,
            contents=prompt,
            config={"response_mime_type": "application/json"}
        )
        
        text = response.text.strip()
        
        # Cleanup in case the model returns markdown blocks despite the instruction
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
        
        results = json.loads(text)
        return results
    except Exception as e:
        logger.error(f"Failed to evaluate batch: {e}")
        return []

def apply_results(jobs: List[JobListing], results: List[Dict[str, Any]]) -> None:
    for res in results:
        idx = res.get("job_index")
        if idx is not None and 0 <= idx < len(jobs):
            job = jobs[idx]
            is_eligible = res.get("eligible", False)
            job.is_eligible = 1 if is_eligible else 0
            job.status = "new" if is_eligible else "rejected"
            job.rejection_reason = res.get("rejection_reason")
            job.llm_summary = res.get("summary")
            
            eligibility_score = res.get("eligibility_score") or 0.0
            feasibility_score = res.get("feasibility_score") or 0.0
            
            job.eligibility_score = eligibility_score
            job.feasibility_score = feasibility_score
            job.overall_score = (config.ELIGIBILITY_WEIGHT * eligibility_score) + (config.FEASIBILITY_WEIGHT * feasibility_score)

def run_llm_filter(jobs: List[JobListing]) -> List[JobListing]:
    """Evaluate jobs via Gemini API in batches. Returns all jobs with scores populated."""
    if not jobs:
        return jobs

    if not config.GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY is not set. Skipping LLM filter.")
        return jobs

    profile_data = load_profile()
    client = genai.Client(api_key=config.GEMINI_API_KEY)
    
    for i in range(0, len(jobs), config.LLM_BATCH_SIZE):
        batch = jobs[i:i+config.LLM_BATCH_SIZE]
        logger.info(f"Processing LLM batch {i // config.LLM_BATCH_SIZE + 1} ({len(batch)} jobs)...")
        
        results = evaluate_batch(client, batch, profile_data)
        
        if not results or len(results) != len(batch):
            logger.warning(f"Batch evaluation failed or returned mismatched results length ({len(results)} vs {len(batch)}). Retrying once...")
            time.sleep(config.LLM_REQUEST_DELAY_SECONDS)
            results = evaluate_batch(client, batch, profile_data)
            
            if not results or len(results) != len(batch):
                logger.warning("Retry failed. Falling back to individual processing for this batch.")
                for idx, job in enumerate(batch):
                    time.sleep(config.LLM_REQUEST_DELAY_SECONDS)
                    # For single processing, override index to 0
                    single_res = evaluate_batch(client, [job], profile_data)
                    if single_res and len(single_res) == 1:
                        # Fix the index back to the batch index before applying
                        single_res[0]["job_index"] = idx
                        apply_results(batch, single_res)
                continue

        apply_results(batch, results)
        
        if i + config.LLM_BATCH_SIZE < len(jobs):
            time.sleep(config.LLM_REQUEST_DELAY_SECONDS)
            
    return jobs
