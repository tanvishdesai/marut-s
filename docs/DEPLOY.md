# Deployment guide

The Docker image runs on any host that supports containers and PostgreSQL.

1. Create a PostgreSQL database and copy its URL.
2. Deploy this repository using the `Dockerfile`. Migrations run when it starts.
3. Set these variables on the host:

   | Name | Value |
   |---|---|
   | `SECRET_KEY` | A long random string: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
   | `DEBUG` | `False` |
   | `DATABASE_URL` | The database URL |
   | `ALLOWED_HOSTS` | Your domain, such as `shop.example.com` |
   | `CSRF_TRUSTED_ORIGINS` | `https://shop.example.com` |
   | `RAZORPAY_*`, `STORE_*`, `EMAIL_*` | See `.env.example` |

4. Create the first admin: `python manage.py createsuperuser`.
5. Run `python manage.py release_expired_orders` every 5 minutes with the host's scheduler. It also
   runs at each checkout, so the shop still works without it.
6. Product photos are saved in `/app/media`. Mount a disk there **and** serve `/media/` from your
   web server or a storage service. Django does not serve uploads when `DEBUG=False`.
7. The site expects HTTPS. For a test without it, set `SECURE_SSL_REDIRECT=False`.

Check that `/health/` returns `{"status": "ok"}`.
