# Data Quality Checker

A Streamlit app for exploring and cleaning CSV and Excel files. Users must sign
in before uploading. Uploaded files are stored in a local SQLite database;
users can access their own file contents, while the admin dashboard displays
account and upload metadata only.

## Run locally

```powershell
python -m pip install -r requirement.txt
streamlit run app.py
```

## Configure the admin account

Set both environment variables before starting the app. The admin account is
created on first startup when it does not already exist. Passwords must be at
least 12 characters.

```powershell
$env:ADMIN_EMAIL = "admin@example.com"
$env:ADMIN_PASSWORD = "use-a-long-unique-password"
streamlit run app.py
```

Sign in with those credentials, then select **Admin** in the sidebar. The
dashboard shows registered accounts and stored upload metadata; it does not
expose uploaded file contents.

By default, the database is `data_quality.db` beside the app. Set
`DATA_QUALITY_DB` to use a different path. The database contains uploaded data
and should not be committed or shared; protect it and its backups appropriately.
