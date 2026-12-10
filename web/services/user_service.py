from web.extensions import db
from web.models.user import User


class UserService:

    @staticmethod
    def get(user_id):
        return db.session.get(User, user_id)

    @staticmethod
    def get_all():
        """All scouts. Users aren't tied to a team, so FPRO and FPROTO share the list."""
        return User.query.order_by(User.username).all()

    @staticmethod
    def find(name):
        """The user with this name: as written, or ignoring case when that fits only one."""
        name = (name or '').strip()
        exact = User.query.filter_by(username=name).first()
        if exact or not name:
            return exact
        alike = User.query.filter(db.func.lower(User.username) == name.lower()).all()
        return alike[0] if len(alike) == 1 else None

    @staticmethod
    def get_by_email(email):
        return User.query.filter(db.func.lower(User.email) == email.lower()).first()

    @staticmethod
    def set_email(user, email):
        """The Google address that lets this user connect their AI; None takes that away."""
        user.email = email.strip().lower() if email else None
        db.session.commit()
        return user

    @staticmethod
    def create(username):
        """Create a new user. Returns None if the name is taken."""
        if User.query.filter_by(username=username).first():
            return None
        user = User(username=username)
        db.session.add(user)
        db.session.commit()
        return user
