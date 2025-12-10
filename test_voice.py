import requests
import json

# Configuration
url = "http://localhost:3000/api/process"
headers = {
    "Content-Type": "application/json",
    "Authorization": "Bearer sk_hackathon_judge"
}

def send_command(text):
    print(f"🎤 Sending: '{text}'")
    payload = {"prompt": text}
    try:
        response = requests.post(url, headers=headers, json=payload)
        print(f"🤖 Response: {response.json()}")
    except Exception as e:
        print(f"❌ Error: {e}")

# --- COMMANDS TO TEST ---
# 1. Create a table (Uses AI)
send_command("Create a table called inventory with item and count columns")

# 2. Add Data (Uses Regex)
# Note: We wait a moment to ensure table is ready if running sync
input("\nPress Enter to insert data...")
send_command("Add to inventory Laptop 50")

# 3. Add More Data
send_command("Add to inventory Mouse 120")