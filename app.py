from flask import Flask, render_template, request, redirect, session, url_for, jsonify
import sqlite3, os, re
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "envelope_secret"

DB = "Envelope.db"
UPLOAD = "static/uploads"
os.makedirs(UPLOAD, exist_ok=True)

# ---------- DATABASE ----------
def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    con = db()
    cur = con.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        name TEXT UNIQUE,
        password TEXT,
        pic TEXT DEFAULT 'default.png',
        state TEXT,
        occupation TEXT,
        status TEXT,
        earn REAL DEFAULT 0,
        online INTEGER DEFAULT 0
    );
    

    CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY,
        user_id INTEGER,
        content TEXT,
        media TEXT,
        created TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS likes (
        user_id INTEGER,
        post_id INTEGER,
        UNIQUE(user_id, post_id)
    );

    CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY,
        user_id INTEGER,
        post_id INTEGER,
        text TEXT,
        created TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS chats (
        id INTEGER PRIMARY KEY,
        sender INTEGER,
        receiver INTEGER,
        message TEXT,
        media TEXT,
        created TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS bank (
        user_id INTEGER,
        bank TEXT,
        account TEXT,
        name TEXT
    );

    CREATE TABLE IF NOT EXISTS withdraws (
        user_id INTEGER,
        amount REAL,
        created TIMESTAMP
    );
    """)
    con.commit()

init_db()

# ---------- HELPERS ----------
def login_required():
    return 'user' in session

def valid_username(name):
    return re.fullmatch(r"[A-Za-z]+", name)

def valid_password(p):
    return re.fullmatch(r"[A-Za-z]{4}[^\w\s][0-9]{3}", p)

@app.route("/")
def auth():
    return render_template("auth.html")

@app.route("/register", methods=["GET","POST"])
def register():
    msg = ""
    if request.method == "POST":
        name = request.form["name"]
        password = request.form["password"]

        if not valid_username(name):
            msg = "Username must be alphabets only"
        elif not valid_password(password):
            msg = "Password must be Abcd&123"
        else:
            con = db()
            try:
                con.execute(
                    "INSERT INTO users (name,password,earn) VALUES (?,?,0.1)",
                    (name, generate_password_hash(password))
                )
                con.commit()
                return redirect("/login")
            except:
                msg = "Username already exists"

    return render_template("register.html", msg=msg)

@app.route("/login", methods=["GET","POST"])
def login():
    msg = ""
    if request.method == "POST":
        name = request.form["name"]
        password = request.form["password"]

        con = db()
        user = con.execute(
            "SELECT * FROM users WHERE name=?", (name,)
        ).fetchone()

        if not user:
            msg = "User not found"
        elif not check_password_hash(user["password"], password):
            msg = "Wrong password"
        else:
            session["user"] = user["id"]
            con.execute("UPDATE users SET online=1 WHERE id=?", (user["id"],))
            con.commit()
            return redirect("/home")

    return render_template("login.html", msg=msg)

@app.context_processor
def inject_nav_user():
    if 'user' in session:
        u = db().execute(
            "SELECT pic FROM users WHERE id=?",
            (session['user'],)
        ).fetchone()
        return dict(nav_user_pic=u["pic"] if u and u["pic"] and u["pic"] != "default.png" else None)
    return dict(nav_user_pic=None)


@app.route("/logout")
def logout():
    if 'user' in session:
        db().execute("UPDATE users SET online=0 WHERE id=?", (session['user'],))
        db().commit()
    session.clear()
    return redirect("/")

@app.route("/home", methods=["GET","POST"])
def home():
    if not login_required(): 
        return redirect("/")

    con = db()

    if request.method == "POST":
        text = request.form["content"]
        file = request.files.get("media")
        fname = ""
        if file and file.filename:
            fname = secure_filename(file.filename)
            file.save(os.path.join(UPLOAD, fname))
        con.execute(
            "INSERT INTO posts VALUES (NULL,?,?,?,?)",
            (session['user'], text, fname, datetime.now())
        )
        con.execute(
            "UPDATE users SET earn = earn + 0.1 WHERE id=?",
            (session['user'],)
        )
        con.commit()

    posts = con.execute("""
        SELECT posts.*, users.name, users.pic,
        (SELECT COUNT(*) FROM likes WHERE likes.post_id=posts.id) likes
        FROM posts JOIN users ON users.id=posts.user_id
        ORDER BY posts.id DESC
    """).fetchall()

    user = con.execute(
        "SELECT name, pic FROM users WHERE id=?",
        (session['user'],)
    ).fetchone()

    return render_template("home.html", posts=posts, user=user)

# ---------- DELETE POST ----------
@app.route("/delete_post/<int:pid>")
def delete_post(pid):
    if not login_required():
        return redirect("/")

    con = db()
    post = con.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()

    # Only owner can delete
    if post and post["user_id"] == session['user']:
        # delete media file if exists
        if post["media"]:
            try:
                os.remove(os.path.join(UPLOAD, post["media"]))
            except:
                pass
        con.execute("DELETE FROM posts WHERE id=?", (pid,))
        con.execute("DELETE FROM likes WHERE post_id=?", (pid,))
        con.execute("DELETE FROM comments WHERE post_id=?", (pid,))
        con.commit()
    return redirect("/home")


# ---------- LIKE ----------
@app.route("/like/<int:pid>")
def like(pid):
    con = db()
    try:
        con.execute("INSERT INTO likes VALUES (?,?)", (session['user'], pid))
        con.execute("UPDATE users SET earn = earn + 0.1 WHERE id=?", (session['user'],))
        con.commit()
    except:
        pass
    return redirect("/home")

# ---------- COMMENTS ----------
@app.route("/post/<int:pid>", methods=["GET","POST"])
def post(pid):
    con = db()
    if request.method == "POST":
        con.execute("INSERT INTO comments VALUES (NULL,?,?,?,?)",
                    (session['user'], pid, request.form["text"], datetime.now()))
        con.commit()

    post = con.execute("""
        SELECT posts.*, users.name, users.pic
        FROM posts JOIN users ON users.id=posts.user_id WHERE posts.id=?
    """,(pid,)).fetchone()

    comments = con.execute("""
        SELECT comments.*, users.name, users.pic
        FROM comments JOIN users ON users.id=comments.user_id WHERE post_id=?
    """,(pid,)).fetchall()

    return render_template("posting.html", post=post, comments=comments)

# ---------- FRIENDS ----------
@app.route("/friends")
def friends():
    users = db().execute("SELECT * FROM users").fetchall()
    return render_template("friends.html", users=users)

# ---------- CHAT ----------
@app.route("/chat/<int:uid>", methods=["GET","POST"])
def chat(uid):
    con = db()

    # POST message
    if request.method == "POST":
        if "delete_id" in request.form:
            # delete message
            mid = request.form["delete_id"]
            con.execute("DELETE FROM chats WHERE id=? AND sender=?", (mid, session['user']))
            con.commit()
        else:
            con.execute("INSERT INTO chats VALUES (NULL,?,?,?,NULL,?)",
                        (session['user'], uid, request.form["msg"], datetime.now()))
            con.commit()

    # Get messages
    msgs = con.execute("""
        SELECT chats.*, users.name, users.pic
        FROM chats JOIN users ON users.id=chats.sender
        WHERE (sender=? AND receiver=?) OR (sender=? AND receiver=?)
        ORDER BY chats.id
    """, (session['user'], uid, uid, session['user'])).fetchall()

    # Get chat partner
    partner = con.execute("SELECT id,name,pic FROM users WHERE id=?", (uid,)).fetchone()

    return render_template("chat.html", msgs=msgs, uid=uid, partner=partner)

# ---------- EARN ----------
@app.route("/earn", methods=["GET","POST"])
def earn():
    con = db()
    user = con.execute("SELECT * FROM users WHERE id=?", (session['user'],)).fetchone()

    if request.method == "POST":
        amt = float(request.form["amount"])
        if user["earn"] >= amt and amt >= 1:
            con.execute("UPDATE users SET earn = earn - ? WHERE id=?", (amt, session['user']))
            con.execute("INSERT INTO withdraws VALUES (?,?,?)", (session['user'], amt, datetime.now()))
            con.commit()

    return render_template("earn.html", user=user)

# ---------- BANK ----------
@app.route("/bank", methods=["GET","POST"])
def bank():
    con = db()
    if request.method == "POST":
        con.execute("DELETE FROM bank WHERE user_id=?", (session['user'],))
        con.execute("INSERT INTO bank VALUES (?,?,?,?)",
                    (session['user'], request.form["bank"], request.form["acc"], request.form["name"]))
        con.commit()

    data = con.execute("SELECT * FROM bank WHERE user_id=?", (session['user'],)).fetchone()
    return render_template("bank.html", data=data)

# ---------- PROFILE ----------
@app.route("/profile", methods=["GET","POST"])
def profile():
    if 'user' not in session:
        return redirect("/")

    con = db()
    user = con.execute("SELECT * FROM users WHERE id=?", (session['user'],)).fetchone()

    if request.method == "POST":
        state = request.form.get("state")
        occupation = request.form.get("occupation")
        status = request.form.get("status")

        # ---- PROFILE PICTURE UPLOAD ----
        file = request.files.get("pic")
        filename = user["pic"]

        if file and file.filename:
            filename = secure_filename(file.filename)
            file.save(os.path.join(UPLOAD, filename))

        con.execute("""
            UPDATE users 
            SET state=?, occupation=?, status=?, pic=?
            WHERE id=?
        """, (state, occupation, status, filename, session['user']))
        con.commit()

        return redirect("/profile")

    posts = con.execute("SELECT * FROM posts WHERE user_id=?", (session['user'],)).fetchall()
    return render_template("profile.html", user=user, posts=posts)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
