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
    def create(username):
        """Create a new user. Returns None if the name is taken."""
        if User.query.filter_by(username=username).first():
            return None
        user = User(username=username)
        db.session.add(user)
        db.session.commit()
        return user
