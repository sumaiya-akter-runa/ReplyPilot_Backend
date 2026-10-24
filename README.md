# ReplyPilot AI: Backend

FastAPI backend for ReplyPilot AI, an assistant that helps Facebook sellers reply to customers, track orders and stock, and follow up.

## Idea
Sellers answer the same questions all day ("price?", "size available?"). ReplyPilot reads the seller's own product data and writes the reply. The seller reviews it and sends it on Messenger.

**Prices and stock come from the database. The AI only writes the language.** AI replies with numbers that don't match the database are flagged.

## Features
- Auth (JWT, Argon2 password hashing)
- Business setup, products with size variants, stock, low-stock
- FAQs and customers (leads) with status and follow-up dates
- Orders: stock decreases on create, restores on cancel, delete supported
- AI reply, refine, follow-up draft and order-fill from a message
- Monthly AI usage limit, enforced on the server

## Tech stack
FastAPI, PostgreSQL, SQLAlchemy, Docker, Grok API. Mobile app built with Flutter.

## Run locally
```bash
docker compose up -d --build
```
API: `http://localhost:8000` · Docs: `http://localhost:8000/docs` · Health: `/health`

## Environment variables
| Name | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `SECRET_KEY` | JWT signing key |
| `GROK_API_KEY` | AI provider key |
| `GROK_MODEL` | Model name |
| `AI_PROVIDER` | `grok` |

Never commit the `.env` file.

## Deployment
Docker container on Render, PostgreSQL on Neon.

## Known limitations
- No Messenger integration yet. The seller pastes the customer's message
- No push notifications
- Replies are never sent automatically (by design)

## Future work
- Messenger webhook so messages arrive automatically (needs Meta App Review for real customers)
- Share-to-app and push notifications for follow-ups
