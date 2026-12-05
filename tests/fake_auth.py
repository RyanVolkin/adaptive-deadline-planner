from types import SimpleNamespace


class FakeAuthClient:
    # AI-generated confirmation support (ChatGPT).
    def __init__(self, confirm_email=False):
        self.auth = self
        self._users = {}
        self._next_id = 1
        self.confirm_email = confirm_email
        self._confirmed = set()

    def sign_up(self, credentials):
        email = credentials["email"]
        if email in self._users:
            raise ValueError("email already registered")
        user = SimpleNamespace(id=str(self._next_id), email=email)
        self._next_id += 1
        self._users[email] = (user, credentials["password"])
        if not self.confirm_email:
            self._confirmed.add(email)
        auth_session = None if self.confirm_email else SimpleNamespace(user=user)
        return SimpleNamespace(user=user, session=auth_session)

    def confirm(self, email):
        self._confirmed.add(email)

    def sign_in_with_password(self, credentials):
        record = self._users.get(credentials["email"])
        if record is None or record[1] != credentials["password"]:
            raise ValueError("invalid credentials")
        if credentials["email"] not in self._confirmed:
            raise ValueError("email not confirmed")
        return SimpleNamespace(user=record[0], session=SimpleNamespace(user=record[0]))
