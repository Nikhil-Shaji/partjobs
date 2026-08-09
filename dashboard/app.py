import os
import sys
from pathlib import Path
from flask import Flask, render_template, request, jsonify

# Add parent directory to path to import config and database modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Fallback configurations if not found
try:
    from config import DASHBOARD_HOST, DASHBOARD_PORT, DASHBOARD_AUTO_REFRESH_SECONDS, RECOMMENDED_THRESHOLD
except ImportError:
    DASHBOARD_HOST = '127.0.0.1'
    DASHBOARD_PORT = 5000
    DASHBOARD_AUTO_REFRESH_SECONDS = 60
    RECOMMENDED_THRESHOLD = 0.6

from database import models

# Ensure database tables exist
models.initialize_database()

# ─── Startup Diagnostics ──────────────────────────────────────────────────────
_db_path = models.get_db_path()
print(f"\n{'='*60}")
print(f"  PartJobs Dashboard")
print(f"  DB Path:  {_db_path}")
print(f"  Exists:   {_db_path.exists()}")
if _db_path.exists():
    import sqlite3 as _sql
    _conn = _sql.connect(str(_db_path))
    _count = _conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    _conn.close()
    print(f"  Rows:     {_count}")
    if _count == 0:
        print(f"  [WARNING] Database is empty -- run 'python main.py' first")
else:
    print(f"  [WARNING] Database file missing -- run 'python main.py' first")
print(f"{'='*60}\n")

app = Flask(__name__)

@app.route('/')
def index():
    return render_template(
        'index.html',
        refresh_seconds=DASHBOARD_AUTO_REFRESH_SECONDS,
        recommended_threshold=RECOMMENDED_THRESHOLD
    )

@app.route('/api/jobs', methods=['GET'])
def get_jobs():
    status = request.args.get('status', 'all')
    source = request.args.get('source')
    min_score = request.args.get('min_score', type=float)
    limit = request.args.get('limit', default=100, type=int)
    offset = request.args.get('offset', default=0, type=int)

    if status == 'all':
        jobs = models.get_all_jobs(limit=limit, offset=offset, source=source, min_score=min_score)
    else:
        jobs = models.get_jobs_by_status(status=status, limit=limit)
        if source:
            jobs = [j for j in jobs if j.get('source') == source]
        if min_score is not None and min_score > 0:
            jobs = [j for j in jobs if (j.get('overall_score') or 0) >= min_score]

    return jsonify({"jobs": jobs})

@app.route('/api/stats', methods=['GET'])
def get_stats():
    stats = models.get_dashboard_stats()
    return jsonify(stats)

@app.route('/api/jobs/<job_id>/status', methods=['POST'])
def update_status(job_id):
    data = request.json
    status = data.get('status')
    if status in ['applied', 'not_interested', 'new']:
        success = models.update_job_status(job_id, status)
        if success or success is None: # assuming models.update_job_status returns True/None on success
            return jsonify({"success": True, "status": status})
    return jsonify({"success": False, "error": "Invalid status or job ID"}), 400

if __name__ == '__main__':
    app.run(host=DASHBOARD_HOST, port=DASHBOARD_PORT, debug=True)
