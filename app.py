
import streamlit as st
import pandas as pd
from io import BytesIO

st.set_page_config(page_title="Tuition Revenue Recon Automation", layout="wide")

st.title("Tuition Revenue Recon Automation")
st.caption("Upload 8760 GL + Class List. The model matches students, calculates programme-level totals, and exports a recon workbook.")

def read_file(uploaded_file):
    if uploaded_file is None:
        return None
    name = uploaded_file.name.lower()
    if name.endswith(".csv"):
        return pd.read_csv(uploaded_file)
    return pd.read_excel(uploaded_file)

def clean_text(s):
    return s.astype(str).str.strip().str.upper()

def find_col(cols, options):
    normalized = {str(c).strip().lower(): c for c in cols}
    for opt in options:
        if opt.lower() in normalized:
            return normalized[opt.lower()]
    for c in cols:
        cl = str(c).lower()
        if any(opt.lower() in cl for opt in options):
            return c
    return None

st.sidebar.header("1. Upload files")
gl_file = st.sidebar.file_uploader("Upload 8760 GL file", type=["xlsx", "xls", "csv"])
class_file = st.sidebar.file_uploader("Upload class list / invoice export", type=["xlsx", "xls", "csv"])
days_file = st.sidebar.file_uploader("Optional: upload programme days file", type=["xlsx", "xls", "csv"])

gl = read_file(gl_file)
cl = read_file(class_file)
days = read_file(days_file)

if gl is None or cl is None:
    st.info("Upload both the 8760 GL file and the class list to begin.")
    st.stop()

st.sidebar.header("2. Map columns")

with st.expander("Preview uploaded data", expanded=False):
    st.subheader("8760 GL preview")
    st.dataframe(gl.head(20), use_container_width=True)
    st.subheader("Class list preview")
    st.dataframe(cl.head(20), use_container_width=True)

gl_cols = list(gl.columns)
cl_cols = list(cl.columns)

default_gl_invoice = find_col(gl_cols, ["Last invoice", "Invoice Number", "Invoice", "Doc", "Document"])
default_gl_contact = find_col(gl_cols, ["Contact", "Student Name", "Name"])
default_gl_amount = find_col(gl_cols, ["Amount", "Transamt", "Transaction Amount"])
default_gl_programme = find_col(gl_cols, ["Programme", "Program", "PJC"])
default_gl_id = find_col(gl_cols, ["Student ID", "ID Number", "ID"])

default_cl_invoice = find_col(cl_cols, ["Last invoice", "Invoice Number", "Invoice"])
default_cl_contact = find_col(cl_cols, ["Contact (Enrolment) (Enrolment)", "Contact", "Student Name", "Name"])
default_cl_amount = find_col(cl_cols, ["Amount", "Invoice Amount"])
default_cl_programme = find_col(cl_cols, ["Programme (Enrolment) (Enrolment)", "Programme", "Program"])

gl_invoice = st.sidebar.selectbox("GL: Invoice number", gl_cols, index=gl_cols.index(default_gl_invoice) if default_gl_invoice in gl_cols else 0)
gl_contact = st.sidebar.selectbox("GL: Contact / student name", gl_cols, index=gl_cols.index(default_gl_contact) if default_gl_contact in gl_cols else 0)
gl_amount = st.sidebar.selectbox("GL: Amount", gl_cols, index=gl_cols.index(default_gl_amount) if default_gl_amount in gl_cols else 0)
gl_programme = st.sidebar.selectbox("GL: Programme", gl_cols, index=gl_cols.index(default_gl_programme) if default_gl_programme in gl_cols else 0)
gl_student_id = st.sidebar.selectbox("GL: Student ID", gl_cols, index=gl_cols.index(default_gl_id) if default_gl_id in gl_cols else 0)

cl_contact = st.sidebar.selectbox("Class list: Contact / student name", cl_cols, index=cl_cols.index(default_cl_contact) if default_cl_contact in cl_cols else 0)
cl_invoice = st.sidebar.selectbox("Class list: Last invoice", cl_cols, index=cl_cols.index(default_cl_invoice) if default_cl_invoice in cl_cols else 0)
cl_amount = st.sidebar.selectbox("Class list: Amount", cl_cols, index=cl_cols.index(default_cl_amount) if default_cl_amount in cl_cols else 0)
cl_programme = st.sidebar.selectbox("Class list: Programme", cl_cols, index=cl_cols.index(default_cl_programme) if default_cl_programme in cl_cols else 0)

st.sidebar.header("3. Revenue assumptions")
default_total_days = st.sidebar.number_input("Default total programme days", min_value=1, value=20)
default_ytd_days = st.sidebar.number_input("Default days completed YTD", min_value=0, value=0)
default_month_days = st.sidebar.number_input("Default days this month", min_value=0, value=0)

run = st.sidebar.button("Run recon", type="primary")

if not run:
    st.warning("Confirm column mappings, then click **Run recon**.")
    st.stop()

# Build normalized keys
cl_work = cl[[cl_contact, cl_invoice, cl_amount, cl_programme]].copy()
cl_work.columns = ["Contact", "Last Invoice", "Class Amount", "Programme"]

gl_work = gl[[gl_contact, gl_invoice, gl_amount, gl_programme, gl_student_id]].copy()
gl_work.columns = ["Contact", "Last Invoice", "GL Amount", "Programme", "Student ID"]

for df in [cl_work, gl_work]:
    df["Key Contact"] = clean_text(df["Contact"])
    df["Key Invoice"] = clean_text(df["Last Invoice"])
    df["Key Programme"] = clean_text(df["Programme"])
    df["Match Key"] = df["Key Contact"] + "|" + df["Key Invoice"] + "|" + df["Key Programme"]

# Summarise GL in case of duplicate lines
gl_summary = (
    gl_work.groupby(["Match Key", "Contact", "Last Invoice", "Programme"], dropna=False)
    .agg({"GL Amount": "sum", "Student ID": "first"})
    .reset_index()
)

recon = cl_work.merge(
    gl_summary[["Match Key", "GL Amount", "Student ID"]],
    on="Match Key",
    how="left"
)

recon["Class Amount"] = pd.to_numeric(recon["Class Amount"], errors="coerce").fillna(0)
recon["GL Amount"] = pd.to_numeric(recon["GL Amount"], errors="coerce").fillna(0)
recon["Amount Variance"] = recon["Class Amount"] - recon["GL Amount"]
recon["Match Status"] = recon["Student ID"].apply(lambda x: "Exception" if pd.isna(x) or str(x).strip()=="" else "Matched")

if days is not None and len(days.columns) >= 4:
    dcols = list(days.columns)
    pcol = find_col(dcols, ["Programme", "Program"])
    total_col = find_col(dcols, ["Total Programme Days", "Total Days"])
    ytd_col = find_col(dcols, ["Days Completed YTD", "YTD Days", "Completed Days"])
    month_col = find_col(dcols, ["Days This Month", "Current Month Days", "Month Days"])
    if pcol and total_col and ytd_col and month_col:
        days_work = days[[pcol,total_col,ytd_col,month_col]].copy()
        days_work.columns = ["Programme","Total Programme Days","Days Completed YTD","Days This Month"]
        recon = recon.merge(days_work, on="Programme", how="left")
    else:
        recon["Total Programme Days"] = default_total_days
        recon["Days Completed YTD"] = default_ytd_days
        recon["Days This Month"] = default_month_days
else:
    recon["Total Programme Days"] = default_total_days
    recon["Days Completed YTD"] = default_ytd_days
    recon["Days This Month"] = default_month_days

for col in ["Total Programme Days","Days Completed YTD","Days This Month"]:
    recon[col] = pd.to_numeric(recon[col], errors="coerce").fillna(0)

recon["Revenue per Day"] = recon.apply(lambda r: r["Class Amount"] / r["Total Programme Days"] if r["Total Programme Days"] else 0, axis=1)
recon["Revenue Recognised YTD"] = recon["Revenue per Day"] * recon["Days Completed YTD"]
recon["Revenue This Month"] = recon["Revenue per Day"] * recon["Days This Month"]
recon["Deferred Revenue"] = recon["Class Amount"] - recon["Revenue Recognised YTD"]
recon["Exception Notes"] = recon.apply(
    lambda r: "Missing GL match" if r["Match Status"]=="Exception" else ("Amount variance" if abs(r["Amount Variance"]) > 1 else "OK"),
    axis=1
)

summary = recon.groupby("Programme", dropna=False).agg(
    Student_Count=("Contact", "count"),
    Programme_Value=("Class Amount", "sum"),
    GL_Amount=("GL Amount", "sum"),
    Amount_Variance=("Amount Variance", "sum"),
    Revenue_YTD=("Revenue Recognised YTD", "sum"),
    Revenue_This_Month=("Revenue This Month", "sum"),
    Deferred_Revenue=("Deferred Revenue", "sum"),
    Exceptions=("Match Status", lambda s: (s=="Exception").sum())
).reset_index()

summary["Completion %"] = summary.apply(lambda r: r["Revenue_YTD"] / r["Programme_Value"] if r["Programme_Value"] else 0, axis=1)

journal = summary[["Programme", "Revenue_This_Month"]].copy()
journal["Debit Account"] = "8760"
journal["Credit Account"] = "Tuition Revenue"
journal["Debit"] = journal["Revenue_This_Month"]
journal["Credit"] = journal["Revenue_This_Month"]
journal["Description"] = "Revenue recognition based on activity days - " + journal["Programme"].astype(str)

exceptions = recon[(recon["Match Status"]=="Exception") | (recon["Amount Variance"].abs() > 1)].copy()

st.subheader("Programme Summary")
st.dataframe(summary, use_container_width=True)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Programme Value", f"{summary['Programme_Value'].sum():,.2f}")
c2.metric("Revenue This Month", f"{summary['Revenue_This_Month'].sum():,.2f}")
c3.metric("Deferred Revenue", f"{summary['Deferred_Revenue'].sum():,.2f}")
c4.metric("Exceptions", int(summary["Exceptions"].sum()))

st.subheader("Student Recon")
st.dataframe(recon, use_container_width=True)

st.subheader("Exceptions")
st.dataframe(exceptions, use_container_width=True)

def make_excel():
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="xlsxwriter") as writer:
        recon.to_excel(writer, index=False, sheet_name="STUDENT_RECON")
        summary.to_excel(writer, index=False, sheet_name="PROGRAMME_SUMMARY")
        journal.to_excel(writer, index=False, sheet_name="JOURNAL_OUTPUT")
        exceptions.to_excel(writer, index=False, sheet_name="EXCEPTION_TRACKER")
        gl_work.drop(columns=["Key Contact","Key Invoice","Key Programme","Match Key"], errors="ignore").to_excel(writer, index=False, sheet_name="GL_USED")
        cl_work.drop(columns=["Key Contact","Key Invoice","Key Programme","Match Key"], errors="ignore").to_excel(writer, index=False, sheet_name="CLASS_LIST_USED")

        workbook = writer.book
        money_fmt = workbook.add_format({"num_format": "#,##0.00;[Red](#,##0.00);-"})
        pct_fmt = workbook.add_format({"num_format": "0.0%"})
        header_fmt = workbook.add_format({"bold": True, "bg_color": "#DDEBF7", "border": 1})

        for sheet_name in writer.sheets:
            ws = writer.sheets[sheet_name]
            ws.freeze_panes(1, 0)
            ws.set_row(0, None, header_fmt)
            ws.set_column(0, 20, 18)
            if sheet_name in ["STUDENT_RECON","PROGRAMME_SUMMARY","JOURNAL_OUTPUT"]:
                ws.set_column(2, 20, 16, money_fmt)

        if "PROGRAMME_SUMMARY" in writer.sheets:
            ws = writer.sheets["PROGRAMME_SUMMARY"]
            ws.set_column(9, 9, 12, pct_fmt)

    buffer.seek(0)
    return buffer

st.download_button(
    label="Download automated recon workbook",
    data=make_excel(),
    file_name="Automated_Tuition_Recon_Output.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
