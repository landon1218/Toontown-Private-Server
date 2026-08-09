from direct.directnotify import DirectNotifyGlobal
from otp.login.LoginBase import LoginBase


class LoginAstronAccount(LoginBase):
    """Client half of username/password logins against the Astron login manager.

    Nothing here talks to the accounts database.  It used to: ``createAccount``
    opened ``astron/databases/accounts.json`` and wrote the new account itself,
    which works exactly once -- on the machine that also runs the server.  On a
    player's machine it created that file next to the game, reported success,
    and then every login failed with "user name not found" because the server
    had never heard of the account.  Signup is a server round trip now, and the
    only thing this class does is stage the fields for it.
    """

    notify = DirectNotifyGlobal.directNotify.newCategory('LoginAstronAccount')

    def __init__(self, cr):
        LoginBase.__init__(self, cr)

    def createAccount(self, username, password, data):
        """Stage a signup. The server decides whether it is allowed.

        ``data`` may carry ``accessKey`` from the signup screen.  Returning
        ``None`` means "nothing is obviously wrong, go ask the server"; the
        rejection the player actually sees comes back in the login response.
        """
        self.cr.pendingAccountCreation = {
            'username': username,
            'password': password,
            'accessKey': (data or {}).get('accessKey', '')
        }
        self.cr.userName = username
        self.cr.password = password
        self.cr.freeTimeExpiresAt = -1
        self.cr.setIsPaid(1)
        return None

    def authorize(self, username, password):
        # A plain login must never go out carrying a staged signup, or the
        # server would try to create the account again and reject it as taken.
        self.cr.pendingAccountCreation = None
        self.cr.userName = username
        self.cr.password = password
        self.cr.freeTimeExpiresAt = -1
        self.cr.setIsPaid(1)
        return None

    def sendLoginMsg(self):
        if getattr(self.cr, 'astronHelloComplete', False):
            self.cr.astronLoginManager.handleRequestLogin()
            return

        self.cr.sendAstronHello()

    def supportsRelogin(self):
        if __debug__:
            return 1
        return 0

    def supportsAuthenticateDelete(self):
        return 0
