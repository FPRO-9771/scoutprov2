from web.extensions import db


class Team(db.Model):
    __tablename__ = 'teams'

    id = db.Column(db.Integer, primary_key=True)
    league = db.Column(db.String(10), nullable=False)  # web.leagues key: 'frc' | 'ftc'
    number = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(200), nullable=True)
    # Home teams are the ones scouts log in as (e.g. FPRO, FPROTO)
    is_home = db.Column(db.Boolean, nullable=False, default=False)
    # Another purple team, like ours: scouts tag them on the robot form
    purple_alliance = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    robots = db.relationship('Robot', backref='team', lazy=True)

    __table_args__ = (
        db.UniqueConstraint('league', 'number', name='uq_team_league_number'),
    )

    def __repr__(self):
        return f'<Team {self.number} {self.name}>'
