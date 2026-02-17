import streamlit as st
import requests
import pandas as pd
import re

# =========================
# LOAD SECRETS
# =========================
APP_PASSWORD = st.secrets["APP_PASSWORD"]
DEFAULT_TOKEN = st.secrets["SMARTLY_TOKEN"]
DEFAULT_COMPANY_ID = st.secrets["SMARTLY_COMPANY_ID"]
BASE_URL = st.secrets.get("SMARTLY_BASE_URL", "https://api.smartly.io")
DEFAULT_ENDPOINT_PATH = st.secrets["SMARTLY_ENDPOINT_PATH"]

# =========================
# PASSWORD GATE
# =========================
def check_password():
    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False

    if st.session_state.authenticated:
        return True

    st.title("🔒 Smartly Asset Checker")
    pw = st.text_input("Enter Password", type="password")

    if st.button("Login"):
        if pw == APP_PASSWORD:
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("Incorrect password")
    return False

if not check_password():
    st.stop()

# =========================
# HELPERS
# =========================
def normalize_name(s, ignore_ext=True):
    s = (s or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    if ignore_ext:
        s = re.sub(r"\.(png|jpg|jpeg|gif|webp|mp4|mov|m4v|zip|html)$", "", s)
    return s

def smartly_get(token, url, params=None):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json"
    }
    r = requests.get(url, headers=headers, params=params, timeout=40)
    r.raise_for_status()
    return r.json()

def extract_items(payload):
    items = None
    next_cursor = None

    if isinstance(payload.get("data"), list):
        items = payload["data"]
    elif isinstance(payload.get("items"), list):
        items = payload["items"]
    elif isinstance(payload.get("results"), list):
        items = payload["results"]

    next_cursor = (
        payload.get("next_cursor")
        or (payload.get("cursor") or {}).get("next")
        or (payload.get("paging") or {}).get("next_cursor")
        or (payload.get("page_info") or {}).get("next_cursor")
    )

    if items is None:
        raise ValueError("Unexpected API response shape. Check endpoint path.")

    return items, next_cursor

def list_all_assets(token, endpoint_path):
    url = BASE_URL.rstrip("/") + "/" + endpoint_path.lstrip("/")
    all_items = []
    cursor = None

    for _ in range(300):
        params = {"limit": 200}
        if cursor:
            params["cursor"] = cursor

        payload = smartly_get(token, url, params=params)
        items, next_cursor = extract_items(payload)

        all_items.extend(items)

        if not next_cursor:
            break
        cursor = next_cursor

    return all_items

def pick_asset_name(asset):
    return asset.get("name") or asset.get("file_name") or asset.get("filename") or asset.get("title")

# =========================
# UI
# =========================
st.title("Smartly Asset Library Checker")

with st.sidebar:
    st.header("Configuration")

    # Optional override
    token_override = st.text_input("Override Smartly Token (optional)", type="password")
    company_id_override = st.text_input("Override Company ID (optional)")

    ignore_ext = st.toggle("Ignore file extensions", value=True)
    match_mode = st.selectbox("Match mode", ["Exact", "Contains"])

    if st.button("Logout"):
        st.session_state.authenticated = False
        st.rerun()

token = token_override if token_override else DEFAULT_TOKEN
company_id = company_id_override if company_id_override else DEFAULT_COMPANY_ID
endpoint_path = DEFAULT_ENDPOINT_PATH.replace(DEFAULT_COMPANY_ID, company_id)

st.write("Paste filenames (one per line):")
pasted = st.text_area("", height=220)

if st.button("Check Assets", type="primary"):
    if not token:
        st.error("No Smartly token available.")
        st.stop()

    raw_inputs = [x.strip() for x in pasted.splitlines() if x.strip()]
    if not raw_inputs:
        st.error("Paste at least one filename.")
        st.stop()

    with st.spinner("Fetching assets from Smartly..."):
        try:
            assets = list_all_assets(token, endpoint_path)
        except Exception as e:
            st.error(f"API Error: {e}")
            st.stop()

    asset_records = []
    norm_index = {}

    for a in assets:
        name = pick_asset_name(a)
        if not name:
            continue
        norm = normalize_name(name, ignore_ext)
        asset_records.append({"id": a.get("id"), "name": name, "norm": norm})
        norm_index.setdefault(norm, []).append(name)

    found = []
    missing = []

    for fn in raw_inputs:
        nfn = normalize_name(fn, ignore_ext)

        if match_mode == "Exact":
            matches = norm_index.get(nfn, [])
        else:
            matches = [ar["name"] for ar in asset_records if nfn in ar["norm"]]

        if matches:
            for m in matches[:10]:
                found.append({"input": fn, "matched": m})
        else:
            missing.append({"input": fn})

    st.metric("Inputs", len(raw_inputs))
    st.metric("Found", len(found))
    st.metric("Missing", len(missing))

    st.subheader("Missing")
    st.dataframe(pd.DataFrame(missing))

    st.subheader("Found")
    st.dataframe(pd.DataFrame(found))
