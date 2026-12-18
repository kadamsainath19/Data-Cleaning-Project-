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

## Admin access

This repository contains no default admin username or password. An admin
account is created only when both `ADMIN_EMAIL` and `ADMIN_PASSWORD` are
configured in the running app's private environment. Set these values only in
your local environment or your hosting provider's private secrets settings;
never commit or publish them.

Users who register through the app receive regular user accounts. Only the
configured admin account can see the **Admin** page, which shows account and
upload metadata but not uploaded file contents.

By default, the database is `data_quality.db` beside the app. Set
`DATA_QUALITY_DB` to use a different path. The database contains uploaded data
and should not be committed or shared; protect it and its backups appropriately.
