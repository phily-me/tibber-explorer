# Setup Guide

## Requirements

- Python 3.11 or higher
- Tibber OAuth credentials (see OAuth Setup below)

## Installation

### 1. Clone and Setup

```bash
git clone <repository-url>
cd tibber-explorer
just setup
```

This will:
- Create a virtual environment
- Install all dependencies (including dev and visualization tools)

### 2. OAuth Setup

Before using the tool, you need to register an OAuth application with Tibber:

1. Visit [Tibber Developer Portal](https://data-api.tibber.com/clients/manage)
2. Navigate to **"My Apps"** → **"Create New App"**
3. Fill in application details:
   - **Name**: `Tibber Explorer (Development)`
   - **Redirect URI**: `http://localhost:8085/callback`
   - **Scopes**: Select appropriate data read scopes
4. Save and copy the **Client ID** and **Client Secret**

### 3. Configure Environment

Copy the example environment file and add your credentials:

```bash
cp .env.example .env
```

Edit `.env` and add your credentials:

```env
TIBBER_CLIENT_ID=your_client_id_here
TIBBER_CLIENT_SECRET=your_client_secret_here
```

**Important**: Never commit `.env` to version control!
