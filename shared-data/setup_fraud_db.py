"""Setup fraud detection database with sample cases."""
import sqlite3
import json
from datetime import datetime, timedelta

DB_PATH = "shared-data/fraud_cases.db"


def setup_database():
    """Create fraud cases table and insert sample data."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Create fraud cases table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS fraud_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            userName TEXT NOT NULL,
            securityIdentifier TEXT NOT NULL,
            securityQuestion TEXT NOT NULL,
            securityAnswer TEXT NOT NULL,
            cardEnding TEXT NOT NULL,
            transactionAmount REAL NOT NULL,
            transactionName TEXT NOT NULL,
            transactionTime TEXT NOT NULL,
            transactionCategory TEXT NOT NULL,
            transactionSource TEXT NOT NULL,
            transactionLocation TEXT NOT NULL,
            status TEXT DEFAULT 'pending_review',
            outcome TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    
    # Check if we already have data
    cursor.execute("SELECT COUNT(*) FROM fraud_cases")
    if cursor.fetchone()[0] > 0:
        print("Database already has fraud cases. Skipping insert.")
        conn.close()
        return
    
    # Sample fraud cases
    now = datetime.utcnow()
    cases = [
        {
            "userName": "John Smith",
            "securityIdentifier": "12345",
            "securityQuestion": "What is your mother's maiden name?",
            "securityAnswer": "johnson",
            "cardEnding": "4242",
            "transactionAmount": 1250.00,
            "transactionName": "ABC Electronics Ltd",
            "transactionTime": (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"),
            "transactionCategory": "e-commerce",
            "transactionSource": "alibaba.com",
            "transactionLocation": "Shanghai, China",
            "status": "pending_review",
            "outcome": "",
        },
        {
            "userName": "Sarah Johnson",
            "securityIdentifier": "67890",
            "securityQuestion": "What city were you born in?",
            "securityAnswer": "mumbai",
            "cardEnding": "8765",
            "transactionAmount": 500.00,
            "transactionName": "Luxury Fashion Store",
            "transactionTime": (now - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S"),
            "transactionCategory": "retail",
            "transactionSource": "fashionstore.co.uk",
            "transactionLocation": "London, UK",
            "status": "pending_review",
            "outcome": "",
        },
        {
            "userName": "Raj Patel",
            "securityIdentifier": "54321",
            "securityQuestion": "What is your pet's name?",
            "securityAnswer": "tiger",
            "cardEnding": "1234",
            "transactionAmount": 2500.00,
            "transactionName": "Tech Gadgets Pro",
            "transactionTime": (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"),
            "transactionCategory": "electronics",
            "transactionSource": "techgadgets.com",
            "transactionLocation": "Bangalore, India",
            "status": "pending_review",
            "outcome": "",
        },
        {
            "userName": "Emily Davis",
            "securityIdentifier": "11111",
            "securityQuestion": "What is your favorite color?",
            "securityAnswer": "blue",
            "cardEnding": "9999",
            "transactionAmount": 75.00,
            "transactionName": "Coffee Shop Downtown",
            "transactionTime": (now - timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S"),
            "transactionCategory": "food",
            "transactionSource": "coffeeshop.com",
            "transactionLocation": "New York, USA",
            "status": "pending_review",
            "outcome": "",
        },
    ]
    
    # Insert sample cases
    for case in cases:
        case["created_at"] = now.isoformat() + "Z"
        case["updated_at"] = now.isoformat() + "Z"
        
        cursor.execute("""
            INSERT INTO fraud_cases (
                userName, securityIdentifier, securityQuestion, securityAnswer,
                cardEnding, transactionAmount, transactionName, transactionTime,
                transactionCategory, transactionSource, transactionLocation,
                status, outcome, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            case["userName"], case["securityIdentifier"], 
            case["securityQuestion"], case["securityAnswer"],
            case["cardEnding"], case["transactionAmount"], 
            case["transactionName"], case["transactionTime"],
            case["transactionCategory"], case["transactionSource"], 
            case["transactionLocation"], case["status"], 
            case["outcome"], case["created_at"], case["updated_at"]
        ))
    
    conn.commit()
    conn.close()
    print(f"Database setup complete! Created {len(cases)} fraud cases.")
    print(f"Database location: {DB_PATH}")


if __name__ == "__main__":
    setup_database()
