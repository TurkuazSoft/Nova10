# 📄 Dosya Yolu: /nova9/views/authorization_view.py
# 📌 Amac: Authorization sonucunu dis katmana serialize etmek
# 📌 View - Python
# Version: 1.2.0
# Aciklama: Service kararini stable response sekline cevirir.

# Bagimli Oldugu Katman: View

from services.contracts import AuthorizationDecision


class AuthorizationView:
    def render(self, decision: AuthorizationDecision) -> dict:
        return {
            "allowed": decision.allowed,
            "reason_code": decision.reason_code,
        }
