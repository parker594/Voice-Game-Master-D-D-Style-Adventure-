# Fraud Alert Agent - Testing Guide

## Database Setup Complete ✅
- Location: `shared-data/fraud_cases.db`
- 4 sample fraud cases created

## Test Scenarios

### Scenario 1: Confirmed Safe Transaction
**Customer:** John Smith  
**Security Answer:** johnson  
**Expected Flow:**
1. Agent asks for name → say "John Smith"
2. Agent loads case and asks security question: "What is your mother's maiden name?"
3. You answer: "johnson"
4. Agent reads transaction: $1,250.00 to ABC Electronics Ltd from alibaba.com
5. Agent asks: "Did you make this transaction?"
6. You say: "Yes" or "I made it"
7. Agent marks as **confirmed_safe**

---

### Scenario 2: Confirmed Fraud
**Customer:** Sarah Johnson  
**Security Answer:** mumbai  
**Expected Flow:**
1. Agent asks for name → say "Sarah Johnson"
2. Security question: "What city were you born in?"
3. You answer: "mumbai"
4. Agent reads transaction: $500.00 to Luxury Fashion Store from fashionstore.co.uk
5. Agent asks: "Did you make this transaction?"
6. You say: "No" or "I didn't make it"
7. Agent marks as **confirmed_fraud** and blocks card

---

### Scenario 3: Verification Failed
**Customer:** Raj Patel  
**Wrong Answer:** (give wrong answer)  
**Expected Flow:**
1. Agent asks for name → say "Raj Patel"
2. Security question: "What is your pet's name?"
3. You answer: "fluffy" (WRONG - correct is "tiger")
4. Agent marks as **verification_failed** and ends call

---

### Scenario 4: Another Safe Transaction
**Customer:** Emily Davis  
**Security Answer:** blue  
**Transaction:** $75.00 to Coffee Shop Downtown

---

## How to Run

```cmd
.\run_agent.bat dev
```

Then open frontend at http://localhost:3000

## Check Database After Testing

```cmd
.venv\Scripts\python.exe -c "import sqlite3; conn = sqlite3.connect('shared-data/fraud_cases.db'); cursor = conn.cursor(); cursor.execute('SELECT userName, status, outcome FROM fraud_cases'); print('\n'.join([str(row) for row in cursor.fetchall()]))"
```

## All Customer Names in Database
- John Smith
- Sarah Johnson
- Raj Patel
- Emily Davis
