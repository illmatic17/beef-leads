import streamlit as st
import pandas as pd
import json
import os
import requests
from google import genai
import resend

# ── Secrets ──────────────────────────────────────────────
GEMINI_API_KEY = st.secrets["GEMINI_API_KEY"]
RESEND_API_KEY = st.secrets["RESEND_API_KEY"]
TELEGRAM_BOT_TOKEN = st.secrets["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = st.secrets["TELEGRAM_CHAT_ID"]
SENDER_EMAIL = st.secrets["SENDER_EMAIL"]

client = genai.Client(api_key=GEMINI_API_KEY)
resend.api_key = RESEND_API_KEY

# ── Page config ───────────────────────────────────────────
st.set_page_config(page_title="Beef Export Lead Gen",
                   page_icon="🥩", layout="wide")
st.title("🥩 Beef Export Lead Generator")
st.markdown(
    "Upload your Volza CSV, score leads, and send personalized halal-friendly emails.")

# ── Helper: detect columns ────────────────────────────────


def detect_column(df, keywords):
    for col in df.columns:
        for kw in keywords:
            if kw.lower() in col.lower():
                return col
    return None

# ── Helper: score a lead ──────────────────────────────────


def score_lead(row, importer_col, country_col, hs_col, qty_col, supplier_col):
    importer = str(row.get(importer_col, "Unknown"))
    country = str(row.get(country_col,  "Unknown"))
    hs_code = str(row.get(hs_col,       "Unknown")) if hs_col else "Unknown"
    quantity = str(row.get(qty_col,      "Unknown")) if qty_col else "Unknown"
    supplier = str(row.get(supplier_col, "Unknown")
                   ) if supplier_col else "Unknown"

    prompt = f"""
You are an expert in halal beef export trade. Score this buyer 1-10 on how likely they are to purchase beef from an Ethiopian halal beef exporter.

Buyer details:
- Company: {importer}
- Country: {country}
- HS Code: {hs_code} (0201=chilled beef, 0202=frozen beef)
- Import Quantity: {quantity}
- Current Supplier: {supplier}

Scoring criteria:
- Halal relevance (Oman/Saudi Arabia = high)
- Import volume and frequency
- HS code match (0201/0202 = perfect match)
- Repeat buyer status
- Likelihood to switch or add suppliers

Reply with ONLY a single integer from 1 to 10. Nothing else.
"""
    try:
        response = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=prompt
        )
        score = int(response.text.strip())
        return max(1, min(10, score))
    except:
        return 5

# ── Helper: generate email ────────────────────────────────


def generate_email(row, importer_col, country_col, hs_col, qty_col, topic):
    importer = str(row.get(importer_col, "Unknown"))
    country = str(row.get(country_col,  "Unknown"))
    hs_code = str(row.get(hs_col,       "Unknown")) if hs_col else "Unknown"
    quantity = str(row.get(qty_col,      "Unknown")) if qty_col else "Unknown"

    prompt = f"""
You are writing a professional B2B email on behalf of an Ethiopian halal beef exporter.

Buyer details:
- Company: {importer}
- Country: {country}
- HS Code: {hs_code}
- Import Quantity: {quantity}

Today's email topic: {topic}

Write a short, professional, culturally respectful email appropriate for {country} business norms.
Mention halal certification. Reference their import history naturally.
Keep it under 150 words.

Format:
Subject: [subject line]

[email body]
"""
    try:
        response = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=prompt
        )
        content = response.text.strip()
        lines = content.split("\n")
        subject = ""
        body_lines = []
        for line in lines:
            if line.lower().startswith("subject:"):
                subject = line.replace("Subject:", "").replace(
                    "subject:", "").strip()
            else:
                body_lines.append(line)
        body = "\n".join(body_lines).strip()
        return subject, body
    except Exception as e:
        return "Introduction from Ethiopian Beef Exporter", f"Error generating email: {e}"

# ── Helper: send email via Resend ─────────────────────────


def send_email_resend(to_email, subject, body):
    try:
        params = {
            "from": "Beef Exports <onboarding@resend.dev>",
            "to": [to_email],
            "subject": subject,
            "text": body,
        }
        email = resend.Emails.send(params)
        return True, "Sent"
    except Exception as e:
        return False, str(e)


# ── STEP 1: Upload CSV ────────────────────────────────────
st.header("Step 1: Upload Your Volza CSV")
uploaded_file = st.file_uploader("Upload CSV file", type=["csv"])

if uploaded_file:
    df = pd.read_csv(uploaded_file)
    st.success(f"Loaded {len(df)} rows")
    st.dataframe(df.head(3))

    # Auto-detect columns
    importer_col = detect_column(df, ["importer", "buyer", "company", "name"])
    country_col = detect_column(df, ["country", "destination", "nation"])
    email_col = detect_column(df, ["email", "mail"])
    hs_col = detect_column(df, ["hs", "hscode", "hs_code", "tariff"])
    qty_col = detect_column(df, ["qty", "quantity", "volume", "weight"])
    supplier_col = detect_column(df, ["supplier", "exporter", "seller"])

    st.subheader("Auto-detected Columns")
    col1, col2, col3 = st.columns(3)
    with col1:
        importer_col = st.selectbox("Importer/Buyer column", df.columns, index=list(
            df.columns).index(importer_col) if importer_col else 0)
        country_col = st.selectbox("Country column", df.columns, index=list(
            df.columns).index(country_col) if country_col else 0)
    with col2:
        email_col = st.selectbox("Email column", df.columns, index=list(
            df.columns).index(email_col) if email_col else 0)
        hs_col = st.selectbox("HS Code column (optional)", [
                              "None"] + list(df.columns), index=0)
    with col3:
        qty_col = st.selectbox("Quantity column (optional)", [
                               "None"] + list(df.columns), index=0)
        supplier_col = st.selectbox("Supplier column (optional)", [
                                    "None"] + list(df.columns), index=0)

    if hs_col == "None":
        hs_col = None
    if qty_col == "None":
        qty_col = None
    if supplier_col == "None":
        supplier_col = None

    # ── STEP 2: Filter Oman + Saudi ──────────────────────
    st.header("Step 2: Filter Oman & Saudi Arabia Leads")
    mask = df[country_col].astype(
        str).str.lower().str.contains("oman|saudi", na=False)
    filtered_df = df[mask].copy()
    st.info(f"Found {len(filtered_df)} leads in Oman and Saudi Arabia")

    if len(filtered_df) == 0:
        st.warning(
            "No Oman/Saudi leads found. Check your Country column selection above.")
        st.stop()

    # ── STEP 3: Score Leads ───────────────────────────────
    st.header("Step 3: Score Leads with AI")
    if st.button("🤖 Score All Leads"):
        with st.spinner("Scoring leads with Gemini AI..."):
            scores = []
            for _, row in filtered_df.iterrows():
                score = score_lead(row, importer_col,
                                   country_col, hs_col, qty_col, supplier_col)
                scores.append(score)
            filtered_df["AI Score"] = scores
        filtered_df = filtered_df.sort_values("AI Score", ascending=False)
        st.session_state["scored_df"] = filtered_df
        st.success("Scoring complete!")

    if "scored_df" in st.session_state:
        scored_df = st.session_state["scored_df"]
        st.dataframe(
            scored_df[[importer_col, country_col, email_col, "AI Score"]].head(20))

        # ── STEP 4: Email Topic ───────────────────────────
        st.header("Step 4: What's Today's Email About?")
        topic = st.text_input("Enter today's email topic",
                              placeholder="e.g. potential collaboration, bulk discount offer, halal certification intro")

        if topic:
            # ── STEP 5: Generate & Preview Emails ────────
            st.header("Step 5: Preview Emails")
            if st.button("✍️ Generate All Emails"):
                with st.spinner("Writing personalized emails..."):
                    subjects = []
                    bodies = []
                    for _, row in scored_df.iterrows():
                        subject, body = generate_email(
                            row, importer_col, country_col, hs_col, qty_col, topic)
                        subjects.append(subject)
                        bodies.append(body)
                    scored_df["Subject"] = subjects
                    scored_df["Body"] = bodies
                    st.session_state["final_df"] = scored_df
                st.success("Emails generated!")

            if "final_df" in st.session_state:
                final_df = st.session_state["final_df"]
                for i, row in final_df.iterrows():
                    with st.expander(f"📧 {row[importer_col]} | Score: {row['AI Score']} | {row[email_col]}"):
                        st.write(f"**Subject:** {row['Subject']}")
                        st.text_area(
                            "Body", row["Body"], height=150, key=f"body_{i}")

                # ── STEP 6: Send Emails ───────────────────
                st.header("Step 6: Send All Emails")
                if st.button("🚀 Send All Emails Now"):
                    sent_leads = []
                    progress = st.progress(0)
                    total = len(final_df)
                    success_count = 0
                    fail_count = 0

                    for idx, (i, row) in enumerate(final_df.iterrows()):
                        to_email = str(row[email_col])
                        subject = str(row["Subject"])
                        body = str(row["Body"])

                        if "@" not in to_email:
                            fail_count += 1
                            progress.progress((idx + 1) / total)
                            continue

                        ok, msg = send_email_resend(to_email, subject, body)
                        if ok:
                            success_count += 1
                            sent_leads.append({
                                "email":   to_email,
                                "company": str(row[importer_col]),
                                "score":   int(row["AI Score"]),
                                "subject": subject
                            })
                        else:
                            fail_count += 1
                            st.warning(f"Failed to send to {to_email}: {msg}")

                        progress.progress((idx + 1) / total)

                    with open("sent_leads.json", "w") as f:
                        json.dump(sent_leads, f, indent=2)

                    st.success(
                        f"✅ Sent: {success_count} | ❌ Failed: {fail_count}")
                    st.info(
                        "sent_leads.json saved — upload this to GitHub so the reply watcher can use it.")
