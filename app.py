import streamlit as st
import requests
import pandas as pd
import re
from urllib.parse import urljoin

# =========================
# PASSWORD GATE (simple)
# =========================
# ✅ Put your app password here (this is NOT the Smartly API key)
APP_PASSWORD = "change-me"  # <- change this

def check_password() -> bool:
    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False

    if st.session_state.authenticated:
        return True

    st.title("🔒 Smartly Asset Library Checker")
    st.caption("Enter the app password to continue.")
    pw = st.text_input("Password", type="password")

    col1, col2 = st.columns([1, 3])
    with col1:
        login = st.button("Login", type="primary")

    if login:
        if pw == APP_PASSWORD:
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("Incorrect password.")
    return False

if not check_password():
    st.stop()

# =========================
# APP CONFIG
# =========================
st.set_page_config(page_title="Smartly Asset Library Checker", layout="wide")

SMARTLY_BASE = "https://api.smartly.io"
DEFAULT_COMPANY_ID = "5fbbf7dac2b202c44314c1f0"  # from your URL

# =========================
# HELPERS
# =========================
def normalize_name(s: str, ignore_ext: bool = True) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    if ignore_ext:
        s = re.sub(r"\.(png|jpg|jpeg|gif|webp|mp4|mov|m4v|zip|html)$", "", s)
    return s

def smartly_get(url: str, token: str, params: dict | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.get(url, headers=headers, params=params, timeout=40)
    r.raise_for_status()
    return r.json()

def extract_items(payload: dict) -> tuple[list, str | None]:
    """
    Tries common response shapes.
    Returns (items, next_cursor)
    """
    items = None
    next_cursor = None

    if isinstance(payload, dict):
        if "data" in payload and isinstance(payload["data"], list):
            items = payload["data"]
        elif "items" in payload and isinstance(payload["items"], list):
            items = payload["items"]
        elif "results" in payload and isinstance(payload["results"], list):
            items = payload["results"]

        next_cursor = (
            payload.get("next_cursor")
            or payload.get("cursor", {}).get("next")
            or payload.get("paging", {}).get("next_cursor")
            or payload.get("page_info", {}).get("next_cursor")
        )

    if items is None:
        raise ValueError(
            "Unexpected API response shape. "
            "Your endpoint path may be wrong. Use Smartly DevTools → Network to find the correct endpoint."
        )

    return items, next_cursor

def list_all_assets(token: str, endpoint_url: str, limit: int = 200) -> list[dict]:
    """
    Fetches all assets via cursor pagination if available.
    """
    all_items = []
    cursor = None

    for _ in range(300):  # safety limit
        params = {"limit": limit}
        if cursor:
            params["cursor"] = cursor

        payload = smartly_get(endpoint_url, token, params=params)
        items, next_cursor = extract_items(payload)

        all_items.extend(items)

        if not next_cursor:
            break
        cursor = next_cursor

    return all_items

# =========================
# UI
# =========================
st.title("Smartly Asset Library Checker")

with st.sidebar:
    st.header("Inputs")

    # ✅ Smartly API token entered in Streamlit UI (not in code / not in secrets)
    token = st.text_input("Producer API Token", type="password", help="Paste your Smartly Producer API token here.")

    company_id = st.text_input("Company ID", value=DEFAULT_COMPANY_ID)

    st.caption("If your org uses a different Asset Library endpoint, paste it here.")
    endpoint_path = st.text_input(
        "Asset list endpoint path",
        value=f"/v1.0/companies/{company_id}/media",
        help="Tip: Open Smartly Asset Library → DevTools → Network → find the request that loads the list, and copy its path."
    )

    ignore_ext = st.toggle("Ignore file extensions (.png/.mp4/etc.)", value=True)
    match_mode = st.selectbox("Match mode", ["Exact", "Contains"])

    colA, colB = st.columns(2)
    with colA:
        run = st.button("Check", type="primary")
    with colB:
        if st.button("Logout"):
            st.session_state.authenticated = False
            st.rerun()

st.write("Paste filenames (one per line):")
pasted = st.text_area(
    "",
    height=220,
    placeholder="Example:\n2026_RHE_IGN_EN_Q1 Always On_AWR ... .mp4\n..."
)

if run:
    if not token:
        st.error("Please paste your Producer API token.")
        st.stop()

    if not company_id:
        st.error("Please enter company_id.")
        st.stop()

    raw_inputs = [x.strip() for x in pasted.splitlines() if x.strip()]
    if not raw_inputs:
        st.error("Paste at least one filename.")
        st.stop()

    endpoint_url = urljoin(SMARTLY_BASE, endpoint_path.strip())

    with st.spinner("Fetching Asset Library items from Smartly..."):
        try:
            assets = list_all_assets(token, endpoint_url, limit=200)
        except requests.HTTPError as e:
            st.error(f"Smartly API error: {e}")
            st.info(
                "Fix: In Smartly Asset Library, open DevTools → Network, reload page, "
                "find the request that loads the file list, and copy that request path into the endpoint field."
            )
            st.stop()
        except Exception as e:
            st.error(f"Failed to parse API response: {e}")
            st.info("Most likely the endpoint path is wrong for your org.")
            st.stop()

    # Build lookup
    asset_records = []
    norm_index = {}

    for a in assets:
        name = a.get("name") or a.get("file_name") or a.get("filename") or a.get("title")
        if not name:
            continue
        norm = normalize_name(name, ignore_ext=ignore_ext)
        asset_records.append({"asset_id": a.get("id"), "asset_name": name, "norm": norm})
        norm_index.setdefault(norm, []).append({"id": a.get("id"), "name": name})

    # Match
    found_rows = []
    missing_rows = []

    for fn in raw_inputs:
        nfn = normalize_name(fn, ignore_ext=ignore_ext)

        if match_mode == "Exact":
            matches = norm_index.get(nfn, [])
        else:
            matches = []
            for ar in asset_records:
                if nfn and (nfn in ar["norm"] or ar["norm"] in nfn):
                    matches.append({"id": ar["asset_id"], "name": ar["asset_name"]})

        if matches:
            for m in matches[:10]:  # cap matches per input
                found_rows.append({
                    "input_filename": fn,
                    "matched_asset_id": m.get("id"),
                    "matched_asset_name": m.get("name"),
                })
        else:
            missing_rows.append({"input_filename": fn})

    # Output
    c1, c2, c3 = st.columns(3)
    c1.metric("Inputs", len(raw_inputs))
    c2.metric("Found rows", len(found_rows))
    c3.metric("Missing", len(missing_rows))

    st.subheader("Missing")
    missing_df = pd.DataFrame(missing_rows)
    st.dataframe(missing_df, use_container_width=True, height=260)
    if not missing_df.empty:
        st.download_button(
            "Download Missing CSV",
            missing_df.to_csv(index=False).encode("utf-8"),
            file_name="missing_assets.csv",
            mime="text/csv",
        )

    st.subheader("Found")
    found_df = pd.DataFrame(found_rows)
    st.dataframe(found_df, use_container_width=True, height=360)
    if not found_df.empty:
        st.download_button(
            "Download Found CSV",
            found_df.to_csv(index=False).encode("utf-8"),
            file_name="found_assets.csv",
            mime="text/csv",
        )

    with st.expander("Debug (optional)"):
        st.write("Endpoint URL used:", endpoint_url)
        st.write("Assets fetched (raw count):", len(assets))
        st.write("Assets indexed (with names):", len(asset_records))
