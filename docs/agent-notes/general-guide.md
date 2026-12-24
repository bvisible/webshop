<!-- //// Neoffice — added file (no upstream equivalent): the general half of the former guide (setup, architecture, integration), kept word for word. -->

# The former guide, general part

Moved word for word on 2026-12-24. What the code says today wins; the lines known to be false carry "Superseded" above them.

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Frappe Webshop is an open-source eCommerce platform built on the Frappe framework and designed to integrate with ERPNext. It provides a comprehensive solution for small to medium-sized businesses to create customizable online stores with features like shopping cart, checkout, payment processing, gift cards, loyalty points, and product management.

## Technology Stack

- **Backend**: Python 3.10+ (Frappe framework)
- **Frontend**: JavaScript, Jinja2 templates
- **Database**: MariaDB
- **Cache/Queue**: Redis
- **Build Tools**: bench CLI, yarn
- **Testing**: Python unittest (via bench)

> Superseded: this is upstream's installation. We work on `version-15`, on a bench that also holds Commera, and on a site that exists.

## Development Setup

### Installation

This app must be installed within a Frappe bench environment:

```bash
# Create a new bench (if needed)
bench init --frappe-branch develop frappe-bench
cd frappe-bench

# Get required dependencies
bench get-app erpnext --branch develop
bench get-app payments --branch develop

# Get webshop app
bench get-app webshop

# Create a new site
bench new-site sitename --db-root-password root --admin-password admin

# Install apps
bench --site sitename install-app erpnext
bench --site sitename install-app webshop

# Build assets
bench build

# Start development server
bench start
```

> Superseded: `run-tests` never runs on `prod.local`; see `.claude/rules/python-tests.md`.

### Running Tests

```bash
# Run all webshop tests
bench --site sitename run-tests --app webshop

# Run specific test file
bench --site sitename run-tests --module webshop.webshop.shopping_cart.test_shopping_cart

# Run specific test case
bench --site sitename run-tests --test webshop.webshop.shopping_cart.test_shopping_cart.TestShoppingCart.test_add_to_cart
```

### Building Assets

```bash
# Build all assets
bench build

# Build only webshop assets
bench build --app webshop

# Watch for changes during development
bench watch
```

> Superseded: the code is formatted and linted by ruff (110 columns, tabs), configured in `pyproject.toml` and run by `.pre-commit-config.yaml`.

### Code Quality

```bash
# Format Python code (configured in pyproject.toml)
black --line-length 99 webshop/

# Sort imports
isort --line-length 99 --multi-line 3 --trailing-comma webshop/
```

## Architecture

### Directory Structure

- **`webshop/hooks.py`**: Core Frappe app configuration, defines event hooks, scheduled tasks, DocType overrides, and document event handlers
- **`webshop/webshop/`**: Main application module
  - **`api.py`**: Whitelisted API endpoints for frontend (product filtering, search, etc.)
  - **`shopping_cart/`**: Shopping cart and checkout functionality including guest cart, product info, and cart utilities
  - **`doctype/`**: Custom DocTypes (Website Item, Webshop Settings, Item Review, Wishlist, etc.)

> Superseded for its "RediSearch": removed on 2026-09-05 (tracker #223); the search is plain SQL (`NEOFFICE_FORK_MARKERS.md`, "RediSearch removed").

  - **`product_data_engine/`**: Product query and filtering engine with support for RediSearch
  - **`variant_selector/`**: Product variant selection logic and caching
  - **`utils/`**: Helper utilities (cart helpers, product carousel, frequently bought together, discount queries)
  - **`crud_events/`**: Document lifecycle event handlers organized by DocType (item, quotation, sales_invoice, etc.)
  - **`auth/`**: Authentication API endpoints
- **`webshop/templates/`**: Jinja2 templates
  - **`pages/`**: Python controllers and templates for main pages (cart, checkout, order, product_search, etc.)
  - **`includes/`**: Reusable template components (cart_component, product_page, mobile_menu, etc.)
  - **`generators/`**: Dynamic page generators (item pages)
  - **`web.html`**: Base template for webshop pages
- **`webshop/www/`**: Web routes and utilities (sitemap generation, maintenance page)
- **`webshop/public/`**: Static assets
  - **`js/`**: JavaScript modules (shopping_cart.js, wishlist.js, auth_dialog.js, etc.)
  - **`scss/`**: Stylesheets
  - **`dist/`**: Built/bundled assets
- **`webshop/controllers/`**: Request handlers (payment_handler.py for payment callbacks)
- **`webshop/patches/`**: Database migration patches
- **`webshop/config/`**: Workspace and navigation configuration

### Key Architectural Patterns

#### Frappe Framework Integration

This app extends Frappe's DocType system and hooks into ERPNext's domain logic:

- **DocType Overrides**: Key ERPNext DocTypes are extended (see `hooks.py` `override_doctype_class`)
  - `Payment Request`, `Item Group`, `Item`, `Sales Invoice` have custom WebshopItem implementations
- **Document Events**: Hooks trigger on document lifecycle (see `hooks.py` `doc_events`)
  - Item updates trigger website item synchronization and cache invalidation
  - Quotation validation ensures shopping cart integrity
  - Sales Invoice creation generates gift cards
- **Website Context**: Global website context updated via `update_website_context` hooks for cart count and maintenance mode

#### Shopping Cart Architecture

The shopping cart is backed by ERPNext's `Quotation` DocType:

- **Guest Cart**: Guest users get a session-based cart stored with a guest session identifier
- **User Cart**: Logged-in users have carts linked to their Customer record
- **Cart State**: Cart count stored in cookies, cart data in Quotation documents
- **Checkout Flow**: Cart → Checkout page → Payment Request → Sales Order → Sales Invoice
- **Payment Handler**: Idempotency tokens prevent duplicate payment requests

#### Product Data Engine

The product listing system uses a query builder pattern:

- **ProductQuery**: Main query class for fetching website items with filtering, sorting, pagination
- **ProductFiltersBuilder**: Dynamically builds available filters based on current query context

> Superseded: RediSearch is removed (tracker #223); `is_search_module_loaded()` no longer exists.

- **RediSearch Integration**: Optional search acceleration (check `is_search_module_loaded()`)

- **Caching**: Product carousels and frequently bought together use Redis caching

#### Template System

Templates follow Frappe's conventions:

- **Page Templates**: Located in `templates/pages/`, each page has `.py` (controller), `.html` (template), `.js` (client script)
- **Includes**: Reusable components in `templates/includes/` with standardized context variables (see `webshop_core_templates_guide.md`)
- **Jinja Methods**: Helper functions registered in `hooks.py` under `jinja.methods`
- **Web Generators**: Dynamic routes for items and item groups defined in `website_generators`

## Translation files

> Superseded for `update-po-files`: it rewrites the whole file and loses entries. The PO is filled in place (CLAUDE.md, "Commands").

### Translation Files Workflow (PO/POT)

Translation files are stored in `webshop/locale/` and **MUST be committed to git**:
- `main.pot` - Template file with all translatable strings
- `fr.po` - French translations (and other language files)

**Commands**:
```bash
# Generate/update POT template (extracts all translatable strings)
bench generate-pot-file --app webshop

# Update PO files from POT template
bench --site sitename update-po-files --app webshop

# Compile PO to MO (binary format used at runtime)
bench --site sitename compile-po-to-mo --app webshop
```

**Adding new translatable strings**:
1. Add the string with `_()` in Python/Jinja or add to `window.product_translations` in HTML templates
2. Run `bench generate-pot-file --app webshop` to update `main.pot`
3. Run `bench --site sitename update-po-files --app webshop` to update language PO files
4. Translate new strings in the PO file (e.g., `webshop/locale/fr.po`)
5. **Commit and push** the updated PO/POT files to git
6. On server: `bench --site sitename compile-po-to-mo --app webshop && bench --site sitename clear-cache`

**IMPORTANT**: Always commit translation files (`*.po`, `*.pot`) to git after making changes!

## Important Conventions

> Superseded: RediSearch is removed (tracker #223).

- Set up RediSearch indexing

## Integration Points

### ERPNext Dependencies

Required ERPNext modules:
- **Stock**: Item, Item Group, Warehouse
- **Selling**: Quotation, Sales Order, Sales Invoice
- **Accounts**: Payment Request, Payment Entry, Loyalty Program
- **CRM**: Customer, Address, Contact

### Payments App

> Superseded for its list: Commera must be in the bench too, since the app imports it (2026-12-23).

The `payments` app is required for payment gateway integrations (Stripe, PayPal).
