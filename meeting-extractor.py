import os
import json
from datetime import datetime
from openai import OpenAI
import gspread
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# --- Config ---
OAUTH_CREDENTIALS_FILE = "oauth-credentials.json"  # downloaded from Google Cloud Console
TOKEN_FILE = "token.json"                           # auto-created after first login
SHEET_NAME = "Meeting Notes"                        # name of your Google Sheet

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

# --- OpenAI setup ---
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise ValueError("OPENAI_API_KEY not found. Make sure it is set as an environment variable.")

client = OpenAI(api_key=api_key)


def extract_notes(notes_text: str) -> dict:
    try:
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

        content = response.choices[0].message.content
        parsed = json.loads(content)
        return parsed

    except json.JSONDecodeError:
        raise ValueError("Model did not return valid JSON.")
    except Exception as e:
        raise RuntimeError(f"API call failed: {e}")


def get_google_credentials():
    creds = None

    # Load saved token if it exists
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    # If no valid credentials, do the browser login flow
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(OAUTH_CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)

        # Save token for next run
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    return creds


def get_sheet():
    creds = get_google_credentials()
    gc = gspread.authorize(creds)
    sheet = gc.open(SHEET_NAME).sheet1
    return sheet


def ensure_headers(sheet):
    headers = ["Date", "Summary", "Action Items", "Deadlines"]
    first_row = sheet.row_values(1)
    if first_row != headers:
        sheet.insert_row(headers, 1)


def write_to_sheet(sheet, result: dict):
    date = datetime.now().strftime("%Y-%m-%d %H:%M")
    summary = result.get("summary", "")
    action_items = " | ".join(result.get("action_items", []))
    deadlines = " | ".join(result.get("deadlines", []))
    sheet.append_row([date, summary, action_items, deadlines])
    print("Written to Google Sheet.")


if __name__ == "__main__":
    notes = input("Paste your meeting notes here:\n")
    result = extract_notes(notes)

    print("\nSummary:")
    print(result["summary"])

    print("\nAction Items:")
    for item in result.get("action_items", []):
        print(f"- {item}")

    print("\nDeadlines:")
    for deadline in result.get("deadlines", []):
        print(f"- {deadline}")

    try:
        sheet = get_sheet()
        ensure_headers(sheet)
        write_to_sheet(sheet, result)
    except FileNotFoundError:
        print(f"\n[Skipped Google Sheets] '{OAUTH_CREDENTIALS_FILE}' not found. Add your OAuth credentials file to enable sheet writing.")
    except Exception as e:
        print(f"\n[Google Sheets error] {e}")
