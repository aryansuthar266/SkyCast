# SkyCast — Weather Dashboard

SkyCast is a beginner-friendly Python web application built with **FastAPI**, **Jinja2**, **SQLAlchemy + SQLite**, and **httpx** that displays live weather and 5-day forecasts for Indian and world cities using the free [Open-Meteo API](https://open-meteo.com/).

## Features

- **Live Weather & 5-Day Forecast:** View current temperature, feels-like temperature, humidity, wind speed, and a 5-day outlook for any city.
- **Indian & World City Quick Selector:** Pre-seeded with Mumbai, Delhi, Bengaluru, Chennai, London, New York, and Tokyo, plus ability to save new cities.
- **10-Minute In-Memory Cache:** Avoids redundant Open-Meteo API calls by caching city weather results for 600 seconds.
- **SQLite Persistence:** Stores saved cities and recent weather search history using SQLAlchemy ORM.
- **Clean Architecture:** `app/services/weather_client.py` is the only module that communicates with the Open-Meteo API.
- **Automated Tests & LeetCode Practice:** Includes `pytest` test suites (`tests/`) and Python DSA practice files (`leetcode/`).

## Tech Stack

- **Python 3.12**
- **FastAPI** & **Uvicorn**
- **Jinja2**
- **SQLAlchemy** with **SQLite**
- **httpx**
- **pytest**

## Project Structure

```text
skycast/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── models.py
│   ├── schemas.py
│   ├── routers/
│   │   ├── api.py
│   │   └── pages.py
│   ├── services/
│   │   ├── weather_client.py
│   │   └── cache.py
│   ├── templates/
│   │   └── index.html
│   └── static/
│       └── styles.css
├── tests/
│   ├── test_api.py
│   └── test_weather_client.py
├── leetcode/
│   ├── 0001_two_sum.py
│   ├── 0121_best_time_to_buy_and_sell_stock.py
│   └── 0242_valid_anagram.py
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## Setup Instructions (Windows PowerShell)

1. **Navigate to the project folder:**
   ```powershell
   cd skycast
   ```

2. **Create and activate a Python 3.12 virtual environment:**
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   *(If `py` is not recognized right after installing Python, close and reopen your terminal so the updated `PATH` loads.)*

3. **Install pinned dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Create your `.env` file (optional, defaults work out of the box):**
   ```powershell
   Copy-Item .env.example .env
   ```

5. **Run the FastAPI server:**
   ```powershell
   uvicorn app.main:app --reload
   ```
   Open http://127.0.0.1:8000 in your browser.

6. **Verify health endpoint:**
   - `GET /health` -> `{"status": "ok"}`
   - Interactive API docs: http://127.0.0.1:8000/docs

## Running Tests

```powershell
python -m pytest -v
```
