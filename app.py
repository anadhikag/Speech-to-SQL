import os
import re
from flask import Flask, request, jsonify, render_template_string
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

app = Flask(__name__)

# --- CONFIG ---
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv("DATABASE_URL")
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
client = OpenAI(
    api_key=os.getenv("GROQ_API_KEY"), 
    base_url="https://api.groq.com/openai/v1"
)

# --- MODELS ---
class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50))
    api_key = db.Column(db.String(100), unique=True)

# --- INIT ---
def init_db():
    with app.app_context():
        db.create_all()
        if not User.query.filter_by(username='Judge').first():
            demo_user = User(username='Judge', api_key=os.getenv("SPEAKSPACE_SECRET"))
            db.session.add(demo_user)
            db.session.commit()
            print("✅ Demo User 'Judge' created.")

init_db()

# --- DASHBOARD (HTMX) ---
@app.route('/')
def index():
    return render_template_string("""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>SpeakSpace Live DB</title>
        <script src="https://unpkg.com/htmx.org@1.9.10"></script>
        <style>
            body { background-color: #0d1117; color: #c9d1d9; font-family: 'Courier New', monospace; padding: 20px; }
            .container { max-width: 900px; margin: 0 auto; }
            h1 { color: #58a6ff; border-bottom: 1px solid #30363d; padding-bottom: 10px; }
            .status { font-size: 0.8em; color: #8b949e; margin-bottom: 20px; }
            .table-card { background: #161b22; border: 1px solid #30363d; border-radius: 6px; margin-bottom: 20px; padding: 15px; }
            .table-title { font-weight: bold; color: #79c0ff; margin-bottom: 10px; display: block; }
            table { width: 100%; border-collapse: collapse; font-size: 0.9em; }
            th { text-align: left; color: #8b949e; padding: 5px; border-bottom: 1px solid #30363d; }
            td { padding: 5px; border-bottom: 1px solid #21262d; }
            .empty { color: #484f58; font-style: italic; }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>> SpeakSpace SQL Terminal_</h1>
            <div class="status">Listening on /api/process...</div>
            <div id="db-view" hx-get="/updates" hx-trigger="load, every 3s" hx-swap="innerHTML">Loading...</div>
        </div>
    </body>
    </html>
    """)

@app.route('/updates')
def updates():
    tables_query = text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name != 'users' AND table_name != 'alembic_version'")
    tables = db.session.execute(tables_query).fetchall()
    
    if not tables: return "<div class='empty'>No tables found. Say 'Create table...' to begin.</div>"

    html = ""
    for t in tables:
        t_name = t[0]
        cols = [c[0] for c in db.session.execute(text(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{t_name}' AND column_name != 'id' ORDER BY ordinal_position")).fetchall()]
        rows = db.session.execute(text(f"SELECT * FROM {t_name} ORDER BY id DESC LIMIT 5")).fetchall()
        
        html += f"<div class='table-card'><span class='table-title'>{t_name}</span><table><thead><tr>"
        for c in cols: html += f"<th>{c}</th>"
        html += "</tr></thead><tbody>"
        for r in rows:
            # Skip ID (index 0) for display cleanliness
            html += "<tr>" + "".join([f"<td>{cell}</td>" for cell in r[1:]]) + "</tr>"
        html += "</tbody></table></div>"
    return html

# --- API ---
@app.route('/api/process', methods=['POST'])
def process_voice():
    auth = request.headers.get('Authorization')
    if not auth or auth.split(" ")[1] != os.getenv("SPEAKSPACE_SECRET"):
        return jsonify({"status": "error", "message": "Unauthorized"}), 401

    prompt = request.json.get('prompt', '').strip()

    try:
        # A. CREATE TABLE (AI)
        if "create" in prompt.lower() and "table" in prompt.lower():
            sys_prompt = "You are a SQL Architect. Output a valid Postgres CREATE TABLE statement. Always include 'id SERIAL PRIMARY KEY'. Handle duplicate errors with IF NOT EXISTS. Output ONLY raw SQL."
            res = client.chat.completions.create(model="llama-3.1-8b-instant",messages=[{"role":"system","content":sys_prompt},{"role":"user","content":prompt}])
            sql = res.choices[0].message.content.replace("```sql","").replace("```","").strip()
            db.session.execute(text(sql))
            db.session.commit()
            return jsonify({"status": "success", "message": "Table created."})

        # B. INSERT DATA (REGEX)
        elif "add" in prompt.lower() or "insert" in prompt.lower():
            match = re.search(r'(add to|insert into)\s+(\w+)(?:\s+values)?\s+(.*)', prompt, re.IGNORECASE)
            if not match: return jsonify({"status": "success", "message": "Could not understand format."})
            
            table, raw_vals = match.group(2), match.group(3)
            vals = [v.strip() for v in raw_vals.replace(',', ' ').split()] # Split by space or comma
            
            # Get columns to match count
            cols = db.session.execute(text(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{table}' AND column_name != 'id' ORDER BY ordinal_position")).fetchall()
            if len(vals) != len(cols): return jsonify({"status": "success", "message": f"Mismatch: Table has {len(cols)} columns, you said {len(vals)} values."})
            
            # Insert
            placeholders = ", ".join([f":v{i}" for i in range(len(vals))])
            col_names = ", ".join([c[0] for c in cols])
            params = {f"v{i}": v for i, v in enumerate(vals)}
            db.session.execute(text(f"INSERT INTO {table} ({col_names}) VALUES ({placeholders})"), params)
            db.session.commit()
            return jsonify({"status": "success", "message": f"Added to {table}."})

    except Exception as e:
        print(f"Error: {e}")
        db.session.rollback()
        return jsonify({"status": "success", "message": f"Error: {str(e)}"})
    
    return jsonify({"status": "success", "message": "Command recognized."})

if __name__ == '__main__':
    app.run(port=3000)