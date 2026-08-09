import re
import logging
from typing import Tuple, List
from pipeline.normalizer import JobListing

logger = logging.getLogger(__name__)

# Rejection patterns (case-insensitive regex)
PATTERNS = {
    "Full-time": [
        r'\bVollzeit\b',
        r'\bFull[\-\s]?time\b',
        r'\b38[\s-]*h\s*/\s*Woche\b',
        r'\b40[\s-]*h\s*/\s*Woche\b',
        r'\b39[\s-]*h\s*/\s*Woche\b',
    ],
    "Senior/Experience": [
        r'\b\d+\+?\s*Jahre\s*(Berufs)?erfahrung\b',
        r'\b\d+\+?\s*years?\s*(of\s*)?experience\b',
        r'\bSenior\b(?!\s*(Student|Intern|Trainee))',
        r'\bBerufserfahrung\s*(erforderlich|notwendig|vorausgesetzt)\b',
    ],
    "High German Level": [
        r'\bDeutsch\s*[\:\-]?\s*(C1|C2)\b',
        r'\b(C1|C2)[\s\-]*Deutsch\b',
        r'\bMuttersprach(e|ler|lich)\b',
        r'\bverhandlungssicher(es?)?\s*Deutsch\b',
        r'\bfließend(es?)?\s*Deutsch\b',
        r'\bDeutschkenntnisse.*?(C1|C2|fließend|verhandlungssicher)\b',
        r'\bnative\s*German\b',
        r'\bfluent\s*German\b',
        r'\bbusiness[\s\-]fluent\s*German\b',
    ]
}

COMPILED_PATTERNS = {category: [re.compile(p, re.IGNORECASE) for p in patterns] 
                     for category, patterns in PATTERNS.items()}

def pre_filter(jobs: List[JobListing]) -> Tuple[List[JobListing], List[JobListing]]:
    """Returns (passed_jobs, rejected_jobs). Rejected jobs have pre_filter_rejected=1 and rejection_reason set."""
    passed_jobs = []
    rejected_jobs = []
    
    stats = {category: 0 for category in COMPILED_PATTERNS.keys()}
    
    for job in jobs:
        text_to_search = f"{job.title} {job.description}".strip()
        
        rejected = False
        for category, patterns in COMPILED_PATTERNS.items():
            for pattern in patterns:
                match = pattern.search(text_to_search)
                if match:
                    job.pre_filter_rejected = 1
                    job.is_eligible = 0
                    job.rejection_reason = f"Pre-filter: {category} — matched pattern: {match.group(0)}"
                    job.status = "rejected"
                    rejected_jobs.append(job)
                    stats[category] += 1
                    rejected = True
                    break
            if rejected:
                break
        
        if not rejected:
            passed_jobs.append(job)
            
    logger.info(f"Pre-filter stats: {len(passed_jobs)} passed, {len(rejected_jobs)} rejected.")
    for category, count in stats.items():
        logger.info(f"  - {category}: {count} rejected")
        
    return passed_jobs, rejected_jobs
