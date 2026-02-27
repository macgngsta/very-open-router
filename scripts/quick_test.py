#!/usr/bin/env python3
"""
Quick test script for LLM Gateway v0.1
Tests basic functionality without needing external tools
"""

import os
import sqlite3
import sys
from pathlib import Path


# Colors for terminal output
class Colors:
    GREEN = "\033[0;32m"
    RED = "\033[0;31m"
    YELLOW = "\033[1;33m"
    BLUE = "\033[0;34m"
    NC = "\033[0m"


def print_header(text):
    print(f"\n{Colors.BLUE}{'=' * 60}{Colors.NC}")
    print(f"{Colors.BLUE}{text}{Colors.NC}")
    print(f"{Colors.BLUE}{'=' * 60}{Colors.NC}\n")


def print_success(text):
    print(f"{Colors.GREEN}✓{Colors.NC} {text}")


def print_error(text):
    print(f"{Colors.RED}✗{Colors.NC} {text}")


def print_warning(text):
    print(f"{Colors.YELLOW}⚠{Colors.NC} {text}")


def print_info(text):
    print(f"{Colors.BLUE}ℹ{Colors.NC} {text}")


def check_environment():
    """Check if environment is properly configured"""
    print_header("Checking Environment")

    checks_passed = 0
    total_checks = 0

    # Check Python version
    total_checks += 1
    if sys.version_info >= (3, 9):
        print_success(f"Python version: {sys.version.split()[0]}")
        checks_passed += 1
    else:
        print_error(f"Python version too old: {sys.version.split()[0]} (need 3.9+)")

    # Check .env file
    total_checks += 1
    if Path(".env").exists():
        print_success(".env file exists")
        checks_passed += 1
    else:
        print_warning(".env file not found")
        print_info("Copy .env.example to .env and configure")

    # Check required environment variables
    required_vars = ["ROUTER_ADMIN_TOKEN", "ROUTER_COOKIE_SECRET"]
    for var in required_vars:
        total_checks += 1
        value = os.getenv(var)
        if value:
            print_success(f"{var} is set ({len(value)} chars)")
            checks_passed += 1
        else:
            print_warning(f"{var} is not set")

    # Check if at least one provider is configured
    total_checks += 1
    providers = []
    if os.getenv("OPENAI_API_KEY"):
        providers.append("OpenAI")
    if os.getenv("ANTHROPIC_API_KEY"):
        providers.append("Anthropic")
    if os.getenv("OLLAMA_BASE_URL"):
        providers.append("Ollama")

    if providers:
        print_success(f"Providers configured: {', '.join(providers)}")
        checks_passed += 1
    else:
        print_warning("No providers configured")

    # Check directory structure
    total_checks += 1
    required_dirs = ["app", "app/admin", "app/admin/templates", "app/admin/static"]
    all_exist = all(Path(d).exists() for d in required_dirs)
    if all_exist:
        print_success("Directory structure correct")
        checks_passed += 1
    else:
        print_error("Missing required directories")

    # Check key files
    total_checks += 1
    required_files = [
        "app/main.py",
        "app/db.py",
        "app/config_manager.py",
        "app/admin/auth.py",
        "app/admin/api_routes.py",
        "app/admin/web_routes.py",
        "app/admin/queries.py",
        "app/admin/seed.py",
    ]
    missing_files = [f for f in required_files if not Path(f).exists()]
    if not missing_files:
        print_success(f"All {len(required_files)} required files present")
        checks_passed += 1
    else:
        print_error(f"Missing files: {', '.join(missing_files)}")

    print(f"\nEnvironment check: {checks_passed}/{total_checks} passed")
    return checks_passed == total_checks


def check_database():
    """Check database structure"""
    print_header("Checking Database")

    db_path = os.getenv("DATABASE_PATH", "./data/router.sqlite")

    if not Path(db_path).exists():
        print_warning(f"Database not found at {db_path}")
        print_info("Database will be created on first run")
        return False

    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Check tables
        cursor.execute("""
            SELECT name FROM sqlite_master
            WHERE type='table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """)
        tables = [row[0] for row in cursor.fetchall()]

        expected_tables = [
            "app_settings",
            "audit_log",
            "health_checks",
            "logical_models",
            "model_candidates",
            "providers",
            "request_log",
            "strategy_state",
        ]

        print_info(f"Found {len(tables)} tables:")
        for table in tables:
            if table in expected_tables:
                print_success(f"  - {table}")
            else:
                print_warning(f"  - {table} (unexpected)")

        missing = set(expected_tables) - set(tables)
        if missing:
            print_error(f"Missing tables: {', '.join(missing)}")
            return False

        # Check counts
        print_info("\nTable row counts:")
        for table in expected_tables:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            print(f"  - {table}: {count} rows")

        conn.close()
        print_success("\nDatabase structure valid")
        return True

    except Exception as e:
        print_error(f"Database error: {e}")
        return False


def check_dependencies():
    """Check if required Python packages are installed"""
    print_header("Checking Dependencies")

    required_packages = [
        "fastapi",
        "uvicorn",
        "httpx",
        "pydantic",
        "aiosqlite",
        "jinja2",
        "itsdangerous",
    ]

    checks_passed = 0
    for package in required_packages:
        try:
            __import__(package)
            print_success(f"{package} installed")
            checks_passed += 1
        except ImportError:
            print_error(f"{package} not installed")

    print(f"\nDependency check: {checks_passed}/{len(required_packages)} passed")

    if checks_passed < len(required_packages):
        print_info("\nTo install missing dependencies:")
        print("  pip install -r requirements.txt")

    return checks_passed == len(required_packages)


def generate_test_env():
    """Generate a test .env file if needed"""
    print_header("Environment Setup")

    if Path(".env").exists():
        print_info(".env file already exists")
        response = input("Generate a new .env file? (y/N): ")
        if response.lower() != "y":
            return

    print_info("Generating .env file...")

    # Generate secure tokens
    import secrets

    admin_token = secrets.token_urlsafe(32)
    cookie_secret = secrets.token_hex(32)

    env_content = f"""# Database
DATABASE_PATH=./data/router.sqlite

# Health check settings
HEALTH_CHECK_INTERVAL=1
HEALTH_CHECK_TIMEOUT=0.6

# OpenAI (configure if you have an API key)
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://api.openai.com/v1

# Anthropic (configure if you have an API key)
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_BASE_URL=https://api.anthropic.com

# AWS Bedrock
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=

# Ollama
OLLAMA_BASE_URL=http://localhost:11434

# Internal endpoint
INTERNAL_BASE_URL=
INTERNAL_API_KEY=

# Routing settings
CLASSIFIER_MODEL=llama3.2:3b
CLASSIFIER_ENABLED=true

# Logging
LOG_LEVEL=INFO

# Admin authentication (auto-generated)
ROUTER_ADMIN_TOKEN={admin_token}
ROUTER_COOKIE_SECRET={cookie_secret}
"""

    with open(".env", "w") as f:
        f.write(env_content)

    print_success(".env file created")
    print_info(f"\nYour admin token is: {admin_token}")
    print_info("Save this token - you'll need it to login to the admin console")
    print_warning("\nDon't forget to add your provider API keys to .env!")


def main():
    """Main test runner"""
    print(f"{Colors.BLUE}")
    print("╔════════════════════════════════════════════════════════╗")
    print("║   LLM Gateway v0.1 - Quick Test                       ║")
    print("╚════════════════════════════════════════════════════════╝")
    print(f"{Colors.NC}")

    # Load .env if it exists
    if Path(".env").exists():
        from dotenv import load_dotenv

        load_dotenv()

    # Run checks
    env_ok = check_environment()
    deps_ok = check_dependencies()

    # Offer to generate .env if needed
    if not env_ok:
        response = input("\nWould you like to generate a .env file? (y/N): ")
        if response.lower() == "y":
            generate_test_env()

    # Check database if it exists
    check_database()

    # Summary
    print_header("Test Summary")

    if env_ok and deps_ok:
        print_success("All checks passed!")
        print_info("\nNext steps:")
        print("  1. Configure provider API keys in .env")
        print("  2. Start the server:")
        print("     uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload")
        print("  3. Run automated tests:")
        print("     ./run_tests.sh")
        print("  4. Access admin console:")
        print("     http://localhost:5001/admin")
        print("\nFor detailed testing, see: TESTING_GUIDE.md")
    else:
        print_error("Some checks failed")
        print_info("\nPlease fix the issues above and run this script again")
        sys.exit(1)


if __name__ == "__main__":
    # Check if dotenv is available
    try:
        import importlib.util

        if importlib.util.find_spec("dotenv") is None:
            raise ImportError
    except ImportError:
        print_warning("python-dotenv not installed")
        print_info("Install it with: pip install python-dotenv")
        print_info("(Optional, but recommended for easier setup)\n")

    main()
