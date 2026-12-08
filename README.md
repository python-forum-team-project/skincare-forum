# Skincare Forum

Skincare Forum is a team project from the Telerik Academy Alpha Python program. It is a place to discuss skincare products, routines and experiences. The project uses Python 3.14, FastAPI, MariaDB, Pydantic, and server-rendered HTML with Jinja2 and CSS. AI summaries use the Groq Python SDK.

## Project Links

 **GitHub Repository:** [Source Code](https://github.com/python-forum-team-project/skincare-forum/)
 **Live Demo:** [SkinCare Forum](https://skincare.winosophia.com/)
 **API Documentation:** [Swagger UI](https://skincare.winosophia.com/docs)

## Features

- Register with email confirmation, sign in and out, edit a profile, change a password, and deactivate an account.
- Upload, replace, or remove a profile picture using Cloudinary.
- See forum statistics, recent and popular public topics, and the number of users online.
- Search for users and manage their status and roles from the Admin Panel. The project supports user, moderator, admin, and owner roles.
- Use the REST API to search and sort topics, manage visibility and private topic membership, and work with replies and votes.
- Generate an AI summary of a public discussion on demand.
- GitHub Actions runs the unit tests and checks coverage on pushes to `main` and pull requests targeting `main`.

The browser interface covers the home page, account pages, topic and reply pages, and the Admin Panel. Best reply selection and the My Replies page are pending. The topic detail, create, and edit endpoints still need fixes. The Top Users API also needs a MariaDB query fix.

### AI Topic Summary

Any signed-in, non-blocked user can request an English-language AI summary of a public topic with at least two replies. The forum accepts up to 12,000 characters of combined discussion text, including the title, topic content, and replies. Choose **Summarize Discussion** on the topic page to generate a summary or **Regenerate** to request a new one.

The service uses the GroqCloud API with GPT-OSS 20B as the default model. Requests have a 15-second timeout and automatic retries are disabled. The service uses centralized errors for provider rate limits, missing configuration, timeouts, and other provider failures. The API and Web routes return the corresponding HTTP statuses.

Private topics are rejected. The service checks topic existence and privacy again after generation and discards the summary if the topic was removed or made private. This check cannot undo content already sent to Groq. Real-world use requires appropriate privacy safeguards for user-provided content sent to the provider.

Summaries are generated on demand and are never stored or cached by the forum. The forum has no application-level AI rate limiter, so requests are subject to Groq API usage limits. AI output may contain inaccuracies. The topic page displays the disclaimer “AI-generated summary of community opinions. Not medical advice.”

## Project structure

| Folder | Purpose |
| --- | --- |
| `data/` and `data/models/` | MariaDB helpers and Pydantic models |
| `services/` and `common/` | Business logic, authentication, and permissions |
| `routers/api/` and `routers/web/` | REST endpoints and HTML routes |
| `templates/` and `static/` | Jinja2 templates, CSS, and images |
| `sql/` | Database schema, sample data, and diagram |
| `tests/` | Unit tests using `unittest` and mocks |



## Local setup

### 1. Install dependencies

Install Python 3.14 and start MariaDB Server. From the repository root, where `main.py` is located, run in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On Linux or macOS, use `python3.14 -m venv .venv` and `.venv/bin/python` for the commands below.

If the `mariadb` package requires a native build, install MariaDB Connector/C or your operating system's MariaDB development package.

### 2. Configure the environment

Create a local `.env` from [`.env.example`](.env.example):

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
```

| Settings | Values to configure |
| --- | --- |
| Database | Set `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, and `DB_NAME` for your MariaDB instance. The sample schema uses `forum`. |
| Authentication | Set distinct, random values for `JWT_SECRET` and `SESSION_SECRET`. `JWT_EXPIRE_MINUTES` defaults to 30. |
| Browser cookies | Use `COOKIE_SECURE=False` for local HTTP and `COOKIE_SECURE=True` for an HTTPS deployment. |
| Verification emails | Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_EMAIL`, and `SMTP_PASSWORD` for an SMTP account that supports STARTTLS. Set `APP_BASE_URL` to the address users open in their browser, for example `http://127.0.0.1:8000` locally. `EMAIL_VERIFICATION_EXPIRE_MINUTES` defaults to 60. |
| Password recovery | Uses the same SMTP settings and `APP_BASE_URL`. `PASSWORD_RESET_EXPIRE_MINUTES` defaults to 30. |
| Profile pictures | Set `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, and `CLOUDINARY_AVATAR_PREFIX` to enable uploads. Use a different prefix for each development or deployment environment that shares a Cloudinary account. |
| AI Topic Summary | Set `GROQ_API_KEY` to enable summaries. `GROQ_MODEL` defaults to `openai/gpt-oss-20b`. |

Generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`. Run it twice to get two different values. Keep the real secrets in `.env` or in your hosting environment and keep `.env` out of Git.

### 3. Set up the database

Run [`sql/shema_with_seed_data_v1.sql`](sql/shema_with_seed_data_v1.sql) in a MariaDB client on a new local development database. The script creates the schema and seeds 9 users, 15 topics, and 40 replies.

**The script begins with `DROP DATABASE IF EXISTS forum;`.** Use it for a new local setup or an intentional development reset. For an existing deployment, apply the required schema changes separately.

From the project root, you can open the MariaDB client with `mariadb -h localhost -P 3306 -u your_database_user -p`. If you are setting up or intentionally resetting your local database, run `SOURCE sql/shema_with_seed_data_v1.sql;` inside that client.

### 4. Start the application

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

In PyCharm, use the `.venv` interpreter and the repository root as the working directory. You can also run `main.py` directly for local development.

| Address | Opens |
| --- | --- |
| [Home](http://127.0.0.1:8000/) | Forum statistics and featured lists |
| [Register](http://127.0.0.1:8000/register) and [Login](http://127.0.0.1:8000/login) | Browser account flow |
| [Profile](http://127.0.0.1:8000/profile) | Your profile and profile settings |
| [Admin Panel](http://127.0.0.1:8000/admin/users) | Account management for admins and owners |
| [Home statistics](http://127.0.0.1:8000/stats/home) | Public statistics in JSON |
| [Swagger UI](http://127.0.0.1:8000/docs) | Interactive REST API documentation |
| [ReDoc](http://127.0.0.1:8000/redoc) | REST API reference |

Use the same hostname in your browser and in `APP_BASE_URL` to keep session cookies and verification links consistent.

On the Login page, choose **Forgot your password?** to request a reset link for a verified email address. Reset links use single-use tokens stored as hashes. A successful reset ends all existing sessions and sends a password reset notification email.

For a browser check, register, follow the link in your email, and sign in. Open **Profile** to edit your details, change your password, or manage your picture. Your username stays fixed. Use an account with the `admin` or `owner` role to open **Admin Panel**.

If the home page reports a database connection error, check that MariaDB is running and that the connection settings in `.env` match your database. If registration fails to send email, check the SMTP settings and use the correct browser address in `APP_BASE_URL`.

## Use the API

1. Send `POST /users` to register. A `202` response means that registration is pending.
2. Follow the verification link in the email. You can also submit its token as JSON to `POST /users/verify-email`.
3. Send `POST /users/login`. In Swagger, choose **Authorize** and paste the returned `access_token`.
4. Send `GET /users/me` to read your profile. For a profile picture, send `POST /users/me/avatar` with the image in the multipart field `file`.
5. Send `POST /users/logout` with the Bearer token to end the API session.

For password recovery, send `POST /users/forgot-password` with `email`. Then send `POST /users/reset-password` with the emailed `token`, `new_password`, and `confirm_password`.

To summarize a public discussion, send `POST /topics/{topic_id}/summary` with a Bearer token. A successful response returns JSON with a `summary` field. The API returns `429` for provider rate limits, `503` when the provider is unavailable, and `502` when generation produces no usable summary.

Browser login uses an HttpOnly cookie and state-changing HTML forms use CSRF tokens. A browser without the original verification session can open and use the email verification link.

The Web form submits to `POST /forum/topics/{topic_id}/summary` using the signed-in browser session and an existing CSRF token. The response renders the summary on the topic page.

## Tests

Run the test suite from the repository root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

To measure the service layer separately:

```powershell
.\.venv\Scripts\python.exe -m coverage run --branch --source=services -m unittest discover -s tests
.\.venv\Scripts\python.exe -m coverage report -m --precision=2 --fail-under=80
```

GitHub Actions checks overall branch-enabled coverage. The commands above check the assignment's 80% requirement for the service layer separately. Unit tests use mocks for database queries, SMTP, Cloudinary, and Groq. They do not require a Groq API key. Use a development database and real service settings to check the full registration and avatar flows.

The latest full run executed 717 tests. Of those, 716 passed and one failed, with 100% overall branch-enabled coverage. The failing test, `WebTopicSummary_Should.test_doesNotGenerateSummary_whenViewingTopic`, still expects the summary heading to be hidden before generation. The heading now appears on the initial card for eligible users. A separate mocked check confirmed that opening the page makes no AI request.

## Database diagram

The diagram shows the original forum relationships. See the [current SQL schema](sql/shema_with_seed_data_v1.sql)

![Forum database relationship diagram](sql/Shema_Diagram.png)

## Contributors

- Sophia Sotirova
- Stoyan Mezinov
- Aleksandar Shunev
