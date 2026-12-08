from web.extensions import db


class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    # Users aren't tied to a team: the home team is picked per session at login
    username = db.Column(db.String(80), unique=True, nullable=False)
    # Google account allowed to reach ScoutPro from Claude (web/mcp) as this user.
    # Lower case. Blank for scouts, who have no such access. Set in the database by hand.
    email = db.Column(db.String(255), unique=True, nullable=True)

    outcomes = db.relationship('Outcome', backref='user', lazy=True)

    def __repr__(self):
        return f'<User {self.username}>'
