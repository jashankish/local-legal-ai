"""Load the sample library into a running instance and generate realistic activity.

Usage: .venv/bin/python scripts/seed_demo.py [--backend http://127.0.0.1:8000] [--inbox-dir data/inbox]

Signs in as admin (completing the first-login password change if needed),
uploads every file in samples/, creates a small demo team and asks a set of
typical questions so the analytics dashboard, audit log and user pages have
data to show. Run it against a fresh instance; it does not delete anything.
"""

import argparse
import os
import shutil
import sys
import time

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SAMPLES = [
    ("master_services_agreement.txt", "Master Services Agreement — Harborview / Meridian", "contracts"),
    ("mutual_nda.docx", "Mutual NDA — Cobalt Ridge / Lindenfield", "nda"),
    ("commercial_lease.pdf", "Commercial Lease — 410 Market Street", "real_estate"),
    ("employment_agreement.txt", "Employment Agreement — Senior Corporate Counsel", "employment"),
]
QUESTIONS = {
    "admin": [
        "What notice period is required to terminate the services agreement for convenience?",
        "What is the monthly retainer and when is it invoiced?",
        "How long do the NDA confidentiality obligations survive?",
    ],
    "associate": [
        "What is the base rent for the Market Street lease and how does it escalate?",
        "Can the tenant terminate the lease early?",
        "What severance is owed if the employee is terminated without cause?",
        "Which state's law governs the services agreement and how are disputes resolved?",
        "Summarize the limitation of liability clause.",
    ],
}
MIME = {".txt": "text/plain", ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def login(base, username, password):
    response = requests.post(f"{base}/auth/login", json={"username": username, "password": password}, timeout=30)
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def admin_session(base, new_password):
    """Sign in as admin; replace the default password on a fresh install."""
    for password in (new_password, "admin123"):
        response = requests.post(f"{base}/auth/login", timeout=30,
                                 json={"username": "admin", "password": password})
        if response.status_code != 200:
            continue
        body = response.json()
        token = body["access_token"]
        if body["user"].get("must_change_password"):
            changed = requests.post(f"{base}/auth/change-password", timeout=30,
                                    headers={"Authorization": f"Bearer {token}"},
                                    json={"current_password": password, "new_password": new_password})
            changed.raise_for_status()
            token = changed.json()["access_token"]
            print(f"admin password set to: {new_password}")
        return {"Authorization": f"Bearer {token}"}
    sys.exit("Could not sign in as admin with the default or the provided password")


MATTERS = [
    # reference, name, client, sample files filed under it
    ("HV-2025-014", "Harborview managed services", "Harborview Holdings",
     ["master_services_agreement.txt", "mutual_nda.docx"]),
    ("MK-2025-003", "410 Market Street lease", "Fernwood Legal Group",
     ["commercial_lease.pdf"]),
]

TEAM = [
    # username, password, role, must change at first sign-in, active
    ("associate", "associate-demo-1", "lawyer", False, True),
    ("paralegal", "paralegal-demo-1", "user", False, True),
    ("new.hire", "Welcome-temp-1", "lawyer", True, True),
    ("former.counsel", "former-demo-1", "lawyer", False, False),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default=os.getenv("BACKEND_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--admin-password", default=os.getenv("ADMIN_PASSWORD", "LegalDemo-2025"),
                        help="Password to set for admin on a fresh install (or the current one)")
    parser.add_argument("--inbox-dir", default=None,
                        help="The server's INBOX_DIR (e.g. data/inbox); when given, samples/inbox/* is "
                             "dropped there to demonstrate watched-folder ingestion")
    args = parser.parse_args()
    base = args.backend.rstrip("/")

    for _ in range(60):
        try:
            if requests.get(f"{base}/health", timeout=2).ok:
                break
        except requests.RequestException:
            pass
        time.sleep(1)
    else:
        sys.exit(f"Backend not reachable at {base}")

    admin = admin_session(base, args.admin_password)
    matter_of = {}
    existing = requests.get(f"{base}/matters", headers=admin, timeout=30).json()["matters"]
    for reference, name, client, filenames in MATTERS:
        matter = next((m for m in existing if m["reference"] == reference), None)
        if matter is None:
            matter = requests.post(f"{base}/matters", headers=admin, timeout=30, json={
                "reference": reference, "name": name, "client": client}).json()["matter"]
        matter_of.update({filename: matter["matter_id"] for filename in filenames})
        print(f"matter {reference}: {name}")

    for filename, title, category in SAMPLES:
        path = os.path.join(ROOT, "samples", filename)
        with open(path, "rb") as f:
            response = requests.post(
                f"{base}/documents/upload", headers=admin, timeout=300,
                files={"file": (filename, f, MIME[os.path.splitext(filename)[1]])},
                data={"title": title, "category": category,
                      **({"matter_id": matter_of[filename]} if filename in matter_of else {})},
            ).json()
        print(f"uploaded {filename}: {response.get('chunks_processed')} passages ({response.get('message')})")

    for username, password, role, must_change, active in TEAM:
        requests.post(f"{base}/auth/register", headers=admin, timeout=30, json={
            "username": username, "password": password, "email": f"{username}@firm.local",
            "role": role, "must_change_password": must_change,
        })
        if not active:
            requests.patch(f"{base}/users/{username}", headers=admin, timeout=30, json={"is_active": False})
        print(f"user {username} ({role}{', must change password' if must_change else ''}"
              f"{', disabled' if not active else ''})")
    users = {"admin": admin, "associate": login(base, "associate", "associate-demo-1")}
    login(base, "paralegal", "paralegal-demo-1")

    # One failed sign-in so the audit log shows a denied event.
    requests.post(f"{base}/auth/login", json={"username": "associate", "password": "wrong-password"}, timeout=30)

    for username, questions in QUESTIONS.items():
        for question in questions:
            answer = requests.post(f"{base}/query", headers=users[username], timeout=300,
                                   json={"question": question, "num_documents": 4}).json()
            print(f"[{username}] {question} -> {answer.get('mode')} ({answer.get('confidence_score')})")
    if args.inbox_dir:
        target = os.path.join(args.inbox_dir, "contracts")
        os.makedirs(target, exist_ok=True)
        for name in sorted(os.listdir(os.path.join(ROOT, "samples", "inbox"))):
            shutil.copy(os.path.join(ROOT, "samples", "inbox", name), os.path.join(target, name))
            print(f"dropped {name} into {target}")
        scan = requests.post(f"{base}/integrations/inbox/scan", headers=admin, timeout=300).json()
        print(f"inbox scan: {scan.get('counts')}")
    print("Demo data loaded.")


if __name__ == "__main__":
    main()
