#Book-Tracker

A fast, minimalist, open-source personal reading tracker and analytics app designed to catalog books by ISBN, switch effortlessly between visual views (cover grid or compact table), and surface real insights from your reading habits.

Project status: Active development (check docs/PLAN.md for the current phase).

Key Features (Roadmap)

Automatic ISBN Lookup: Local mathematical validation paired with automatic fallback across Open Library and Google Books.

Normalized Catalog: Efficient relational storage that avoids duplicate book records, with automatic normalization of author names and genres.

Fast Search & Filtering: Full-text search (FTS5), combined filters (author, genre, rating), and server-side pagination.

Customizable Views: Toggle between a cover-first thumbnail grid view and a dense sortable table view.

Reading Analytics: Favorite authors, genre distribution, reread history, and monthly/yearly reading pace.

Repository Structure

.
├── AGENTS.md          # Rules and conventions for agent-assisted development
├── data/              # Local dev storage (SQLite files ignored by Git)
├── docs/              # Roadmap (PLAN.md), architecture, and legal/GDPR checklists
├── pyproject.toml     # Project metadata, dependencies, Ruff, and Pytest config
├── scripts/           # CLI utilities and maintenance scripts
├── skills/            # Reusable modular skills for AI coding agents
├── src/book_tracker/  # Core source code
├── tests/             # Unit and integration test suite
└── uv.lock            # Deterministic dependency lockfile


Quick Start (Local Development)

Requirements: Python 3.11+ and uv.

# 1. Clone the repository
git clone <repository-url>
cd book-tracker

# 2. Copy sample environment variables
cp .env.example .env

# 3. Install dependencies with uv
uv sync

# 4. Run the test suite
uv run pytest


Self-Hosting & Open Source Philosophy

This project is built in the open so any reader can self-host their own library on a personal computer, Raspberry Pi, or home server (NAS/Docker) with complete ownership of their data.

Free personal self-hosting: Comprehensive documentation will explain how to deploy and get the most out of the app privately at zero cost.

Supporting development: The official hosted instance will provide a free tier alongside optional freemium perks / donations intended solely to cover infrastructure costs and sustain independent development.

License & Commercial Use

(Final license text pending in LICENSE — e.g., a license restricting third-party commercial SaaS exploitation).

The source code is publicly available for inspection, learning, contributions, and personal non-commercial self-hosting. Copying, modifying, or hosting this software to operate a commercial multi-user service or resell it as a third-party product is not permitted without explicit written authorization from the author.