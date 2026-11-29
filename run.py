"""Start the development server:  python run.py"""
import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    # Debug mode only when FLASK_DEBUG=1 (never enable it on a public server)
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
