# KR E-COMMERCE deployment files

This package contains the Flask application and the files needed to run it with Gunicorn.

## Important before public launch
- Do not upload `kr_ecommerce.sqlite3`, API keys, passwords, or private customer data to GitHub.
- Set `KR_SECRET_KEY` to a long random secret in the hosting provider's environment settings.
- Set `KR_ADMIN_PHONE` to the 11-digit phone number of the account that should become admin.
- The app uses SQLite by default. On an ephemeral free host, the database can be lost on restart/redeploy. Attach persistent storage or migrate to a managed database before using this for real customers.
- Product image upload and SMS gateway integration are not included in this deployment package.

## Start command
`gunicorn app:app`
