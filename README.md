# SkinCare Forum

SkinCare Forum is a community for discussing skincare products, routines, and personal experiences. The team built it during Telerik Academy's Alpha Python program. Visitors can browse public discussions. Registered members can create topics, reply, and vote on replies.

- [Source repository](https://github.com/python-forum-team-project/skincare-forum/)
- [Live demo](https://skincare.winosophia.com/)
- [Hosted Swagger UI](https://skincare.winosophia.com/docs)

This README describes the final-release feature set. The live demo can run a different revision from the one checked out locally.

## Features

- **Accounts.** Email verification and resend, sign-in and sign-out, editable names and email, password change and recovery, account deactivation, and Cloudinary profile pictures. Usernames stay fixed during profile editing.
- **Discussions.** Public and private topics, title and content search, sorting by date or reply count, pagination, topic locking, member management, replies, likes and dislikes, and best reply selection.
- **My Activity.** A member's profile groups My Topics and My Replies into matching collapsible sections. My Replies lists the member's own replies, newest first, with topic titles, original content, localized dates, and direct links to the replies. It includes accessible public and private discussions, including locked topics, and excludes private discussions the member can no longer access.
- **Public User Activity.** Guests and signed-in users can open an author's public activity from existing username and avatar links. The page lists the author's public topics and replies with links to the discussions. Private discussions and personal account information are excluded, even for administrators and owners.
- **Home and administration.** Forum counts, up to ten recent and ten most discussed public topics, a Top 10 Users ranking available to guests and signed-in members, and an online count based on activity within five minutes. The user ranking links to public activity pages and does not disclose private discussion activity or personal account information. Admins and owners can search accounts, see user activity, and manage accounts within role restrictions.
- **Languages and AI.** A responsive browser interface in English, Bulgarian, and German, localized account emails, and on-demand summaries of public discussions.

The final-release scope covers the core browser discussion flows and REST API, personal activity, public user activity, profile pictures, and public rankings. The optional tag management system, including tag requests, filtering and administrative tag management, is intentionally outside the project scope.

## Stack and architecture

| Area | Technology |
| --- | --- |
| Application | Python 3.14, FastAPI, Uvicorn, Pydantic |
| Browser interface | Jinja2, HTML, CSS, and vanilla JavaScript |
| Data | MariaDB with InnoDB, MariaDB Connector/Python, parameterized SQL |
| Authentication | PyJWT with HS256, pwdlib with Argon2, Starlette SessionMiddleware |
| Integrations | SMTP with STARTTLS, Cloudinary and Pillow, Groq SDK |
| Tests and deployment | `unittest`, `unittest.mock`, FastAPI TestClient, coverage.py, GitHub Actions, Linux VPS with systemd |

`main.py` assembles the API and Web routers, mounts static files, and configures sessions. API routers return JSON. Web routers render Jinja2 pages and handle forms and redirects. Both call the same services for account and forum operations. Pydantic models validate inputs, the database helpers execute SQL, and the common modules provide authentication, permissions, CSRF, errors, and translations. Services call SMTP, Cloudinary, and Groq where those integrations are needed.

```text
skincare-forum/
├── main.py
├── common/             Authentication, permissions, CSRF, errors, translations
├── data/               Database helpers and Pydantic models
├── routers/
│   ├── api/            REST endpoints
│   └── web/            Page and form routes
├── services/           Forum, account, and integration logic
├── languages/          English, Bulgarian, and German JSON catalogs
├── templates/          Jinja2 pages and macros
├── static/             CSS, browser scripts, and images
├── sql/                Schema, sample data, and relationship diagram
├── tests/              Automated tests
└── .github/workflows/  Test and deployment workflow
```

## Roles and permissions

| Capability | Guest | User | Moderator | Admin | Owner |
| --- | --- | --- | --- | --- | --- |
| Browse public topics and replies | Yes | Yes | Yes | Yes | Yes |
| View Top 10 Users and another user's public activity | Yes | Yes | Yes | Yes | Yes |
| View own topics and currently accessible own replies |  | Yes | Yes | Yes | Yes |
| Write topics and replies, vote on others' replies |  | Yes | Yes | Yes | Yes |
| View a private topic |  | Author or member | Author or member | Yes | Yes |
| Edit own content and choose a best reply on own topics |  | Yes | Yes | Yes | Yes |
| Manage privacy and membership |  | Own topics | Own topics | Any topic | Any topic |
| Lock or unlock topics |  |  |  | Yes | Yes |
| Delete topics or replies |  | Own | Own | Any | Any |
| Search accounts, inspect activity, or manage other users |  |  |  | User and moderator targets for account changes | Elevated targets within service restrictions |
| Assign Owner role |  |  |  |  | Yes |

Moderator is an assignable role with the same forum permissions as User in the current implementation. Locked topics remain readable by authorized readers and reject new replies. The account services restrict changing one's own role, blocking one's own account, and administrative changes involving deleted accounts. The final active owner cannot self-delete. Blocking an account revokes sessions and prevents login.

## Local setup

Install Python 3.14, Git, and MariaDB Server and client. If the MariaDB Python package needs to build a native extension, install MariaDB Connector/C or the MariaDB development package for your operating system.

### Install dependencies

```powershell
git clone https://github.com/python-forum-team-project/skincare-forum.git
cd skincare-forum
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On Linux or macOS, create the environment with `python3.14 -m venv .venv` and use `.venv/bin/python` in the commands below.

### Configure the environment

Copy [`.env.example`](.env.example) to `.env` if you do not already have one. Use a local MariaDB account with access to the development schema. Generate two distinct, random secrets by running `python -c "import secrets; print(secrets.token_hex(32))"` twice. Keep the resulting secrets and service credentials outside Git.

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
```

| Variable | Purpose and local values |
| --- | --- |
| `DB_NAME` | Required. Use `skincare` with the supplied SQL script. |
| `DB_USER`, `DB_PASSWORD` | Required. Use your local database user and password. |
| `DB_HOST`, `DB_PORT` | Defaults are `localhost` and `3306`. |
| `JWT_SECRET`, `SESSION_SECRET` | Required. Set two different generated secrets. |
| `JWT_EXPIRE_MINUTES` | Token and login cookie lifetime. Default `30`. |
| `COOKIE_SECURE` | Defaults to `False` for local HTTP. Set `True` for HTTPS deployment. |
| `SMTP_HOST`, `SMTP_PORT` | STARTTLS SMTP settings. Defaults are `smtp.gmail.com` and `587`. |
| `SMTP_EMAIL`, `SMTP_PASSWORD` | Required for sending account emails. Use a development SMTP account. |
| `APP_BASE_URL` | Base URL used in verification and reset links. Defaults to `http://localhost:8000`. Use the same hostname in the browser. |
| `EMAIL_VERIFICATION_EXPIRE_MINUTES`, `PASSWORD_RESET_EXPIRE_MINUTES` | Token lifetimes. Defaults are `60` and `30` respectively. |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `CLOUDINARY_AVATAR_PREFIX` | Optional integration settings. All four are needed for avatar uploads. Use a development prefix such as `skincare-dev`. |
| `GROQ_API_KEY`, `GROQ_MODEL` | Optional integration settings. An API key enables summaries. The default model is `openai/gpt-oss-20b`. |

### Initialize MariaDB and run the site

**Development only.** The [schema and seed script](sql/shema_with_seed_data_v1.sql) runs `DROP DATABASE IF EXISTS skincare` before creating the database. Run it against a fresh local instance or an intentional local reset. Never run it against a production database or a database you need to preserve.

With MariaDB running, open a client from the repository root using a local account allowed to initialize the schema.

```text
mariadb -h localhost -P 3306 -u your_local_setup_user -p
```

```sql
SOURCE sql/shema_with_seed_data_v1.sql;
```

Start the app from the repository root. In PyCharm, set this directory as the working directory and choose the virtual environment interpreter.

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Open [the website](http://localhost:8000/), [Swagger UI](http://localhost:8000/docs), or [ReDoc](http://localhost:8000/redoc). Main browser pages include `/forum/topics`, `/register`, `/login`, `/profile`, `/profile/replies`, and `/admin/users`. Public user activity pages are accessible through author links and the homepage ranking. Configure SMTP to verify registration and password recovery. Avatar uploads and AI summaries use their own optional provider credentials.

## Database design

The [SQL script](sql/shema_with_seed_data_v1.sql) defines the schema and inserts sample forum data.

- `roles` and `users` connect accounts with their roles. Email addresses and usernames have unique constraints.
- `topics` and `replies` belong to authors. Replies also belong to a topic. Account deletion replaces identifying profile fields and preserves the author row referenced by forum content.
- `topic_members` associates users with private topics. `reply_votes` allows one vote of `1` or `-1` per user and reply. `best_replies` stores at most one selected reply per topic.
- `user_sessions` stores expiring sessions. `pending_registrations` holds registrations until verification succeeds. `password_reset_tokens` stores expiring token hashes for account recovery.

![SkinCare Forum database relationships](sql/Shema_Diagram.png)

## REST API

Send a JSON body when the endpoint expects data and pass the `access_token` from `POST /users/login` as `Authorization: Bearer <token>` on protected routes. Avatar uploads use multipart form data with a `file` field. Public-or-member endpoints allow guest access to public content and check visibility for private content. See [local Swagger UI](http://localhost:8000/docs) for request schemas and interactive calls.

### Accounts and administration

| Method | Path | Purpose | Access |
| --- | --- | --- | --- |
| POST | `/users` | Start registration | Public |
| POST | `/users/verify-email` | Confirm registration with a token | Public |
| POST | `/users/resend-verification` | Resend a verification email | Public |
| POST | `/users/login` | Start a session and return a token | Public |
| POST | `/users/logout` | End the API session | Bearer token |
| POST | `/users/forgot-password`, `/users/reset-password` | Request or redeem a password reset | Public |
| GET, PATCH, DELETE | `/users/me` | Read, update, or deactivate your profile | Signed in |
| PATCH | `/users/me/password` | Change your password | Signed in |
| POST, DELETE | `/users/me/avatar` | Upload or remove your avatar | Signed in |
| GET | `/users` | Search users by username, email, first name, or last name | Admin or owner |
| PATCH | `/users/{user_id}/block`, `/users/{user_id}/role` | Change account status or role | Admin or owner |
| DELETE | `/users/{user_id}` | Deactivate another account | Admin or owner |
| POST, DELETE | `/users/{user_id}/avatar` | Upload or remove another user's avatar | Admin or owner |
| GET | `/users/online` | Read the online count | Public |
| GET | `/users/{user_id}/replies` | List a user's replies in public topics | Public |
| GET | `/users/{user_id}/topics` | List a user's public topics | Public |

The public user activity endpoints return only the selected author's public forum contributions. They do not expose private-topic content or personal account details, regardless of the requesting user's role. The signed-in member's own replies page is separate and follows current topic visibility permissions.

### Topics, replies, and statistics

| Method | Path | Purpose | Access |
| --- | --- | --- | --- |
| GET | `/topics` | Browse, search, sort, and paginate visible topics | Public or member |
| GET | `/topics/{topic_id}` | Read topic detail and replies | Public or member |
| POST | `/topics` | Create a topic | Signed in |
| PUT, DELETE | `/topics/{topic_id}` | Edit or delete a topic | Author for edit. Author, admin, or owner for delete. |
| PUT | `/topics/{topic_id}/lock` | Lock or unlock a topic | Admin or owner |
| PUT | `/topics/{topic_id}/privacy` | Change topic visibility | Author, admin, or owner |
| GET | `/topics/{topic_id}/members` | List private-topic members | Authorized private-topic reader |
| POST | `/topics/{topic_id}/members` | Add a member to a private topic | Author, admin, or owner |
| DELETE | `/topics/{topic_id}/members/{member_id}` | Remove a member or leave the topic | Author, admin, owner, or the member leaving |
| GET, POST | `/topics/{topic_id}/replies` | List replies or post a reply | Public or member for reading. Signed in with topic access for posting. |
| PUT, DELETE | `/replies/{reply_id}` | Edit or delete a reply | Author for edit. Author, admin, or owner for delete. |
| GET, PUT, DELETE | `/replies/{reply_id}/votes` | Read vote counts, set a vote, or remove your vote | Public or member for counts. Signed in for changes. |
| GET, PUT, DELETE | `/topics/{topic_id}/best-reply` | Read, select, or clear the best reply | Public or member for reading. Topic author for changes. |
| POST | `/topics/{topic_id}/summary` | Generate an English AI summary of a public topic | Signed in |
| GET | `/stats/home` | Read aggregate forum counts | Public |
| GET | `/stats/recent-topics`, `/stats/top-topics`, `/stats/top-users` | Read public rankings | Public |

## Languages and automated emails

The language picker stores a one-year browser cookie. English is the default and supplies fallback strings. The three JSON catalogs in [`languages/`](languages/) share a common set of translation keys, including labels for personal activity, public user activity, and the homepage ranking. Jinja2 receives the selected language and its translation dictionary as template context.

Registration verification, password reset, and reset confirmation emails have localized subjects and bodies. Browser requests use the selected language, while REST account endpoints use English. Topic titles, posts, and replies remain in the language in which members wrote them. Some framework validation responses and browser-supplied messages use their own default language.

## AI discussion summaries

A signed-in member of any role can request a summary of a public topic with at least two replies. The input includes the title, topic text, and replies, up to 12,000 characters total. The Web form uses the selected site language. The API defaults to English. Groq receives the original discussion, which may contain several languages, and summarizes it in the requested language in one call.

Summaries are generated on demand and are neither cached nor stored by the application. Requests use a 15-second provider timeout without automatic retries. The service distinguishes provider rate limits, provider unavailability, and unusable output. The API reports these as `429`, `503`, and `502` respectively. Provider limits apply, and the app has no separate AI rate limiter.

The service checks privacy before the provider call and checks visibility again before returning a summary. A later privacy change can cause the result to be discarded after the discussion text has already reached the provider. Processing real user content requires appropriate privacy safeguards. Summaries can contain inaccuracies and do not constitute medical advice.

## Tests

Run the suite from the repository root. The tests use `unittest`, mocks, and FastAPI TestClient. They cover service logic, authentication and permissions, API and Web routers, translations, and the email, image, and AI integrations with mocked dependencies. A running database or provider account is unnecessary for the suite.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m coverage run --branch --source=. --omit="*/tests/*,*/.venv/*,*/local_store/*" -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m coverage report -m --precision=2
```

To check the assignment's 80% service-layer requirement, run coverage with `--source=services` in place of `--source=.` and add `--fail-under=80` to the report command. Use the latest full test run and CI results to verify the current revision rather than relying on a historical test count or coverage figure. Regression checks should cover ownership and current visibility in My Replies, public-only author activity and rankings, and REST reply authorization after private-topic membership is revoked. Check invitation messages and the activity interface in all three supported languages. The suite primarily validates isolated behavior. Live MariaDB queries, external calls, and complete browser flows require separate integration checks.

## CI and deployment

The [GitHub Actions workflow](.github/workflows/ci.yml) runs tests on pushes to `main` and pull requests targeting `main`. CI requires at least 80% overall branch-enabled coverage.

After a successful push build on `main`, the deployment job connects to a Linux VPS over SSH. It checks that the server checkout can fast-forward to the tested revision, installs dependencies, restarts the systemd service, and checks the home page. Deploying requires a configured checkout, SSH secrets and host verification, a virtual environment, database, application environment, and systemd service on the VPS. Database changes and recovery after a failed deployment are manual.

## Security and limitations

The project uses hashed passwords, signed expiring JWTs tied to revocable database sessions, CSRF checks on state-changing browser forms, and HttpOnly cookies with SameSite Lax. Enable Secure cookies for HTTPS deployments. Verification and reset tokens are stored as hashes. SQL values are passed as parameters, Pydantic validates request data, and Jinja2 escapes normal HTML template output. Avatar uploads accept non-animated JPEG or PNG files up to 5 MiB and 4096 pixels per side, then re-encode them as 256 × 256 JPEGs.

Personal activity is filtered by ownership and current topic access. Public activity and rankings must remain public-only and must not expose personal account data. As an educational project, SkinCare Forum would benefit from end-to-end tests against a disposable MariaDB database and a review of session and privacy controls before processing real user content. Email changes clear the verification flag without triggering re-verification, so recovery via the new email is unavailable until it is verified.

## Contributors

- Sophia Sotirova
- Stoyan Mezinov
- Aleksandar Shunev
