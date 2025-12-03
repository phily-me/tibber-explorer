# Architecture

## Overview

Tibber Explorer is a Python CLI tool for exploring and monitoring the Tibber Data API.

## Components

### Configuration (`config.py`)

- Uses `pydantic-settings` for environment-based configuration
- Loads credentials from `.env` file
- Provides platform-specific data and cache directories via `platformdirs`

**Key functions:**
- `TibberConfig`: Pydantic settings model for API credentials
- `get_data_dir()`: Returns platform-specific data directory
- `get_cache_dir()`: Returns platform-specific cache directory for tokens

### Authentication (`auth.py`)

OAuth2 authentication with PKCE (Proof Key for Code Exchange) support.

**Components:**
- `generate_pkce_pair()`: Creates cryptographically secure code verifier and challenge
- `TokenManager`: Handles token persistence, loading, and expiration checking
- `OAuthClient`: Implements complete OAuth2 flow with PKCE

**OAuth Flow:**
1. Generate authorization URL with PKCE challenge
2. User authorizes in browser
3. Exchange authorization code for access token
4. Store token with expiration tracking
5. Refresh token when expired

## Security

- OAuth2 with PKCE (RFC 7636) prevents authorization code interception
- State parameter prevents CSRF attacks
- Tokens stored in platform-specific cache directory
- No credentials in code or version control

## Future Components

### API Client (Phase 3)
- GraphQL client for Tibber Data API
- Automatic token refresh
- Error handling and retries

### Data Persistence (Phase 4)
- SQLite database for historical data
- Efficient storage and querying

### Monitoring (Phase 5)
- Real-time device monitoring
- Smart polling to minimize API calls

### Visualization (Phase 6)
- Interactive data visualizations
- Energy consumption analysis
