from web.extensions import db


class Game(db.Model):
    __tablename__ = 'games'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    league = db.Column(db.String(10), nullable=False)  # web.leagues key: 'frc' | 'ftc'
    logo = db.Column(db.String(255), nullable=True)
    score_config = db.Column(db.JSON, nullable=False, default=list)
    # Markdown, rendered for scouts via the `markdown` template filter
    scoring_guide = db.Column(db.Text, nullable=True)

    events = db.relationship('Event', backref='game', lazy=True)
    robots = db.relationship('Robot', backref='game', lazy=True)

    def __repr__(self):
        return f'<Game {self.name}>'
