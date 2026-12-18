import io

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from backend import (
    authenticate_user,
    get_user,
    get_user_upload,
    has_admin,
    init_db,
    list_admin_uploads,
    list_admin_users,
    list_user_uploads,
    register_user,
    save_upload,
)

st.set_page_config(page_title="Data Quality Checker", page_icon="🧹", layout="wide")

MAX_MB = 50
init_db()


# ---------- Helper functions ----------
@st.cache_data(show_spinner=False)
def load_data(file_bytes: bytes, filename: str) -> pd.DataFrame:
    if filename.lower().endswith(".csv"):
        try:
            return pd.read_csv(io.BytesIO(file_bytes))
        except UnicodeDecodeError:
            return pd.read_csv(io.BytesIO(file_bytes), encoding="latin-1")
    return pd.read_excel(io.BytesIO(file_bytes))


def missing_report(df: pd.DataFrame) -> pd.DataFrame:
    report = pd.DataFrame(
        {
            "Missing Count": df.isnull().sum(),
            "Missing %": (df.isnull().mean() * 100).round(2),
            "Data Type": df.dtypes.astype(str),
            "Unique Values": df.nunique(),
        }
    )
    return report.sort_values("Missing %", ascending=False)


def outlier_report(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for col in df.select_dtypes(include=np.number).columns:
        s = df[col].dropna()
        if s.empty:
            continue
        q1, q3 = s.quantile(0.25), s.quantile(0.75)
        iqr = q3 - q1
        low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        count = int(((s < low) | (s > high)).sum())
        rows.append(
            {
                "Column": col,
                "Outliers": count,
                "Outlier %": round(count / len(s) * 100, 2),
                "Lower Bound": round(low, 2),
                "Upper Bound": round(high, 2),
            }
        )
    return pd.DataFrame(rows)


def quality_score(df: pd.DataFrame, outliers: pd.DataFrame) -> float:
    missing_pct = df.isnull().mean().mean() * 100
    dup_pct = df.duplicated().mean() * 100
    out_pct = outliers["Outlier %"].mean() if not outliers.empty else 0
    score = 100 - (missing_pct * 0.5 + dup_pct * 0.3 + out_pct * 0.2)
    return round(max(score, 0), 1)


def clean_data(df, drop_dups, num_method, cat_method):
    out = df.copy()
    if drop_dups:
        out = out.drop_duplicates()
    num_cols = out.select_dtypes(include=np.number).columns
    cat_cols = out.select_dtypes(exclude=np.number).columns

    if num_method == "Mean":
        out[num_cols] = out[num_cols].fillna(out[num_cols].mean())
    elif num_method == "Median":
        out[num_cols] = out[num_cols].fillna(out[num_cols].median())
    elif num_method == "Zero":
        out[num_cols] = out[num_cols].fillna(0)
    elif num_method == "Drop rows":
        out = out.dropna(subset=num_cols)

    if cat_method == "Mode (most common)":
        for c in cat_cols:
            if out[c].isnull().any() and not out[c].mode().empty:
                out[c] = out[c].fillna(out[c].mode()[0])
    elif cat_method == "Fill with 'Unknown'":
        out[cat_cols] = out[cat_cols].fillna("Unknown")
    elif cat_method == "Drop rows":
        out = out.dropna(subset=cat_cols)
    return out


# ---------- UI ----------
user_id = st.session_state.get("user_id")
current_user = get_user(user_id) if user_id is not None else None
if user_id is not None and current_user is None:
    st.session_state.pop("user_id", None)

if current_user is None:
    st.title("🧹 Data Quality Checker")
    st.write("Sign in with your email and password before uploading data.")
    if not has_admin():
        st.info(
            "To enable the admin page, configure ADMIN_EMAIL and ADMIN_PASSWORD "
            "in the environment before starting the app."
        )

    login_tab, register_tab = st.tabs(["Sign in", "Create account"])
    with login_tab:
        with st.form("login_form"):
            login_email = st.text_input("Email")
            login_password = st.text_input("Password", type="password")
            login_submitted = st.form_submit_button("Sign in")
        if login_submitted:
            user = authenticate_user(login_email, login_password)
            if user is None:
                st.error("Email or password is incorrect.")
            else:
                st.session_state["user_id"] = user["id"]
                st.rerun()

    with register_tab:
        with st.form("register_form"):
            register_email = st.text_input("Email address")
            register_password = st.text_input("Password", type="password")
            register_confirmation = st.text_input("Confirm password", type="password")
            register_submitted = st.form_submit_button("Create account")
        if register_submitted:
            if register_password != register_confirmation:
                st.error("The passwords do not match.")
            else:
                try:
                    register_user(register_email, register_password)
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.success("Account created. Sign in to continue.")
    st.stop()

st.sidebar.write(f"Signed in as **{current_user['email']}**")
if st.sidebar.button("Sign out"):
    st.session_state.pop("user_id", None)
    st.session_state.pop("active_upload_id", None)
    st.rerun()

pages = ["Data Quality Checker"]
if current_user["role"] == "admin":
    pages.append("Admin")
page = st.sidebar.radio("Page", pages)

if page == "Admin":
    st.title("Admin dashboard")
    st.caption("Upload contents are private. This page only exposes account and upload metadata.")
    users = list_admin_users()
    uploads = list_admin_uploads()
    user_col, upload_col = st.columns(2)
    user_col.metric("Accounts", len(users))
    upload_col.metric("Stored uploads", len(uploads))
    st.subheader("Accounts")
    st.dataframe(users, use_container_width=True, hide_index=True)
    st.subheader("Uploads")
    if uploads:
        st.dataframe(uploads, use_container_width=True, hide_index=True)
    else:
        st.info("No uploads have been stored yet.")
    st.stop()

st.title("🧹 Data Quality Checker")
st.write("Upload a CSV or Excel file to see missing values, duplicates, outliers, and a quality score.")
st.caption("Files are saved in the local SQLite database. Only your account can access their contents.")

stored_uploads = list_user_uploads(current_user["id"])
if stored_uploads:
    selected_upload = st.selectbox(
        "Previously stored uploads",
        stored_uploads,
        format_func=lambda record: (
            f"{record['file_name']} — {record['created_at']} "
            f"({record['file_size'] / 1024:.1f} KB)"
        ),
    )
    if st.button("Load selected upload"):
        st.session_state["active_upload_id"] = selected_upload["id"]

uploaded = st.file_uploader("Choose a new file", type=["csv", "xlsx", "xls"])
if uploaded is not None:
    if uploaded.size > MAX_MB * 1024 * 1024:
        st.error(f"File is too large. Please upload a file under {MAX_MB} MB.")
    elif st.button("Save upload and analyze"):
        st.session_state["active_upload_id"] = save_upload(
            current_user["id"], uploaded.name, uploaded.getvalue()
        )

active_upload_id = st.session_state.get("active_upload_id")
active_upload = (
    get_user_upload(current_user["id"], active_upload_id)
    if active_upload_id is not None
    else None
)
if active_upload is None:
    st.info("Choose a file and save it, or load one of your previous uploads.")
    st.stop()

try:
    with st.spinner("Reading stored file..."):
        df = load_data(active_upload["content"], active_upload["file_name"])
except Exception as error:
    st.error(f"Could not read the file: {error}")
    st.stop()

if df.empty:
    st.warning("The file is empty.")
    st.stop()

outliers = outlier_report(df)
score = quality_score(df, outliers)

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Rows", f"{df.shape[0]:,}")
c2.metric("Columns", df.shape[1])
c3.metric("Missing Cells", f"{int(df.isnull().sum().sum()):,}")
c4.metric("Duplicate Rows", f"{int(df.duplicated().sum()):,}")
c5.metric("Quality Score", f"{score}/100")
st.progress(int(score))

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["👀 Preview", "❓ Missing Values", "📑 Duplicates", "📈 Outliers", "🛠️ Clean & Download"]
)

with tab1:
    st.subheader("Data preview")
    st.dataframe(df.head(100), use_container_width=True)
    st.subheader("Basic statistics")
    st.dataframe(df.describe(include="all").T, use_container_width=True)

with tab2:
    miss = missing_report(df)
    st.dataframe(miss, use_container_width=True)
    plot_df = miss[miss["Missing Count"] > 0].reset_index().rename(columns={"index": "Column"})
    if plot_df.empty:
        st.success("No missing values found 🎉")
    else:
        fig = px.bar(plot_df, x="Column", y="Missing %", title="Missing % by column")
        st.plotly_chart(fig, use_container_width=True)

with tab3:
    dup_mask = df.duplicated(keep=False)
    dup_count = int(df.duplicated().sum())
    if dup_count == 0:
        st.success("No duplicate rows found 🎉")
    else:
        st.warning(f"{dup_count} duplicate rows found (all copies shown below).")
        st.dataframe(df[dup_mask], use_container_width=True)

with tab4:
    if outliers.empty:
        st.info("No numeric columns to check.")
    else:
        st.write("Outliers detected using the IQR method.")
        st.dataframe(outliers, use_container_width=True)
        col = st.selectbox("View box plot for column", outliers["Column"])
        st.plotly_chart(px.box(df, y=col, title=f"Box plot: {col}"), use_container_width=True)

with tab5:
    st.write("Choose cleaning options:")
    a, b, c = st.columns(3)
    drop_dups = a.checkbox("Remove duplicate rows", value=True)
    num_method = b.selectbox("Numeric missing values", ["Median", "Mean", "Zero", "Drop rows", "Leave as is"])
    cat_method = c.selectbox(
        "Text missing values", ["Mode (most common)", "Fill with 'Unknown'", "Drop rows", "Leave as is"]
    )

    cleaned = clean_data(df, drop_dups, num_method, cat_method)

    st.subheader("Before vs After")
    x, y = st.columns(2)
    x.metric("Rows", f"{df.shape[0]:,}")
    x.metric("Missing cells", f"{int(df.isnull().sum().sum()):,}")
    y.metric("Rows", f"{cleaned.shape[0]:,}", delta=int(cleaned.shape[0] - df.shape[0]))
    y.metric(
        "Missing cells",
        f"{int(cleaned.isnull().sum().sum()):,}",
        delta=int(cleaned.isnull().sum().sum() - df.isnull().sum().sum()),
    )

    st.dataframe(cleaned.head(100), use_container_width=True)
    st.download_button(
        "⬇️ Download cleaned CSV",
        cleaned.to_csv(index=False).encode("utf-8"),
        file_name="cleaned_data.csv",
        mime="text/csv",
    )
