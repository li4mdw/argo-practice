from flask import Flask, jsonify, request
from datetime import datetime
from pathlib import Path
import socket

import psycopg

app = Flask(__name__)
# A request body is held in memory, so without a limit one large upload can run
# the Pod out of it. Anything bigger than 1 MiB gets a 413.
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024

NFS_DIR = Path("/mnt/dev-data")


@app.route("/")
def home():
    return jsonify({
        "application": "Homelab Flask App",
        "status": "running"
    })


@app.route("/health")
def health():
    return jsonify({
        "status": "healthy"
    })


@app.route("/info")
def info():
    return jsonify({
        "hostname": socket.gethostname(),
        "time": datetime.now().isoformat(),
        "nfs_mounted": NFS_DIR.is_mount()
    })


@app.route("/notes", methods=["GET", "POST"])
def notes():
    # The address, user and password come from the PGHOST, PGUSER, PGPASSWORD
    # and PGDATABASE environment variables, set in app/flask.yaml.
    with psycopg.connect(connect_timeout=3) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS notes ("
            "id serial PRIMARY KEY, text text NOT NULL, created timestamptz DEFAULT now())"
        )
        if request.method == "POST":
            # If the client is cut off, some servers hand over the part that
            # arrived as if it were everything, so compare the sizes.
            expected = request.content_length
            if expected is not None and len(request.get_data()) < expected:
                return jsonify({"error": "The upload was cut off"}), 400
            text = request.get_data(as_text=True).strip()
            if not text:
                return jsonify({"error": "Send some text"}), 400
            # Postgres text columns can't store a NUL byte.
            if "\x00" in text:
                return jsonify({"error": "Text can't contain NUL bytes"}), 400
            db.execute("INSERT INTO notes (text) VALUES (%s)", (text,))
        rows = db.execute("SELECT id, text, created FROM notes ORDER BY id").fetchall()
    return jsonify([
        {"id": id, "text": text, "created": created.isoformat()}
        for id, text, created in rows
    ])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
