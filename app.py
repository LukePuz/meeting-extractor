import os
import json
from datetime import datetime
from flask import Flask, render_template, request, jsonify
from openai import OpenAI
import gspread
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# --- Config ---
OAUTH_CREDENTIALS_FILE = "oauth-credentials.json"
TOKEN_FILE = "token.json"
SHEET_NAME = "Meeting Notes"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

# --- OpenAI setup ---
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise ValueError("OPENAI_API_KEY not found.")

client = OpenAI(api_key=api_key)
app = Flask(__name__)


def extract_notes(notes_text: str) -> dict:
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": (
                    "You extract structured information from meeting notes. "
                    "Only include information explicitly stated in the notes. "
                    "Do not infer, assume, or fabricate details. "
                    "If something is not present, return an empty list."
                )
            },
            {
                "role": "user",
                "content": f"""
Extract the following from these notes:
- Summary (2-3 sentences)
- Action Items (list)
- Deadlines (list, if any)

Return valid JSON with exactly these keys:
{{
  "summary": "...",
  "action_items": ["...", "..."],
  "deadlines": ["...", "..."]
}}

Meeting Notes:
{notes_text}
"""
            }
        ],
        temperature=0,
        response_format={"type": "json_object"},
    )
    return json.loads(response.choices[0].message.content)


def get_google_credentials():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(OAUTH_CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return creds


def write_to_sheet(result: dict):
    creds = get_google_credentials()
    gc = gspread.authorize(creds)
    sheet = gc.open(SHEET_NAME).sheet1

    headers = ["Date", "Summary", "Action Items", "Deadlines"]
    if sheet.row_values(1) != headers:
        sheet.insert_row(headers, 1)

    date = datetime.now().strftime("%Y-%m-%d %H:%M")
    sheet.append_row([
        date,
        result.get("summary", ""),
        " | ".join(result.get("action_items", [])),
        " | ".join(result.get("deadlines", []))
    ])


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/process", methods=["POST"])
def process():
    notes = request.json.get("notes", "").strip()
    if not notes:
        return jsonify({"error": "No notes provided."}), 400

    try:
        result = extract_notes(notes)
        write_to_sheet(result)
        return jsonify({"success": True, "result": result})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True)
