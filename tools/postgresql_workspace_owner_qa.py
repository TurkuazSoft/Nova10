# Dosya Yolu: REPO_ROOT/tools/postgresql_workspace_owner_qa.py
# Amac: Native hesap binding ve PostgreSQL enrollment kilit QA
# Modul - Python QA | Version: 0.1.0
# Aciklama: Sentetik account; urun login/migration degil
# Bagimli Oldugu Katman: Repository | QA
"""Disposable scope proof using real PostgreSQL and existing WorkspaceSession."""
from contextlib import contextmanager

from services.project_memory_session import WindowsAccountObservation
from services.web_workspace_session import WorkspaceSession
from services.workspace_owner_admission import WorkspaceOwnerAdmission, WorkspaceOwnerEnrollment
from postgresql_driver_qa import FixtureOwnerMessages, require

SID_A="1"*64
SID_B="2"*64
AUTH_ROLE="nova10_qa_workspace_auth"


class PgFixtureEnrollmentReader:
    def __init__(self, connection):
        self._con=connection

    def lookup(self,sid_sha256):
        row=self._con.execute("SELECT owner_id::text,sid_sha256,revision,active FROM system.workspace_owner_enrollments WHERE sid_sha256=%s",
                              (sid_sha256,)).fetchone()
        return None if row is None else WorkspaceOwnerEnrollment(*row)

    @contextmanager
    def hold(self,expected):
        with self._con.transaction():
            row=self._con.execute("SELECT system.lock_workspace_owner(%s,%s,%s)",
                                  (expected.sid_sha256,expected.owner_id,expected.revision)).fetchone()
            yield row==(True,)


def exercise_owner(*, port, bootstrap_role, bootstrap_password, data_role, data_password,
                   owner_a, owner_b, message_a, preferences=False):
    import psycopg
    import secrets
    params=dict(host="127.0.0.1",port=port,dbname="nova10_qa",connect_timeout=3,autocommit=True,sslmode="disable")
    password=secrets.token_hex(32)
    with psycopg.connect(**params,user=bootstrap_role,password=bootstrap_password) as admin:
        # Role name is fixed, password is synthetic hex generated in memory.
        admin.execute(f"CREATE ROLE {AUTH_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{password}'")
        with admin.transaction():
            admin.execute("SET LOCAL ROLE nova10_qa_owner")
            admin.execute("""CREATE TABLE system.workspace_owner_enrollments(
                owner_id uuid PRIMARY KEY REFERENCES system.accounts(id),
                sid_sha256 text UNIQUE NOT NULL CHECK(sid_sha256 ~ '^[0-9a-f]{64}$'),
                revision bigint NOT NULL CHECK(revision>0), active boolean NOT NULL)""")
            admin.execute("INSERT INTO system.workspace_owner_enrollments VALUES (%s,%s,1,true),(%s,%s,1,true)",
                          (owner_a,SID_A,owner_b,SID_B))
            # Definer function solely locks exact active revision, fixed names,
            # no dynamic SQL/default PUBLIC execute, no data grant. Lock remains
            # until the trusted auth transaction closes after data commit.
            admin.execute("""CREATE FUNCTION system.lock_workspace_owner(sid text, oid uuid, rev bigint)
                 RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
                 BEGIN
                   PERFORM 1 FROM system.workspace_owner_enrollments
                     WHERE sid_sha256=sid AND owner_id=oid AND revision=rev AND active FOR SHARE;
                   RETURN FOUND;
                 END $$""")
            admin.execute("REVOKE ALL ON FUNCTION system.lock_workspace_owner(text,uuid,bigint) FROM PUBLIC")
            admin.execute(f"GRANT USAGE ON SCHEMA system TO {AUTH_ROLE}")
            admin.execute(f"GRANT SELECT ON system.workspace_owner_enrollments TO {AUTH_ROLE}")
            admin.execute(f"GRANT EXECUTE ON FUNCTION system.lock_workspace_owner(text,uuid,bigint) TO {AUTH_ROLE}")
        with psycopg.connect(**params,user=AUTH_ROLE,password=password) as auth, \
                psycopg.connect(**params,user=data_role,password=data_password) as data:
            reader=PgFixtureEnrollmentReader(auth)
            obs=WindowsAccountObservation(SID_A,(1,2),1)
            change_after=None
            calls=0
            def observe():
                nonlocal calls
                calls+=1
                if change_after is not None and calls>=change_after:
                    return None
                return obs
            admission=WorkspaceOwnerAdmission(reader,observe=observe)
            session=WorkspaceSession()
            session.start()
            repo=FixtureOwnerMessages(data,admission.current_owner)
            def pair():
                return session.login(session.issue(bind=admission.bind))
            token,proof=pair()
            def guarded(binding,operation):
                with admission.hold(binding):
                    return operation(binding)
            def ask(t,p):
                return session.run_bound(t,p,lambda b: guarded(b,repo.bodies))
            a=[("A: Türkçe OEM 9807289880",)]
            b=[("B: separate fixture",)]
            require(ask(token,proof)==a,"PG_OWNER_BIND_A")
            if preferences:
                from tools.postgresql_workspace_preferences_qa import exercise_preferences
                def set_observation(value):
                    nonlocal obs
                    obs = value
                def set_final_observation_loss(after):
                    nonlocal calls, change_after
                    calls=0
                    change_after=after
                from repositories.postgresql_workspace_restore_candidate import RESTORE_ROLE
                restore_password=secrets.token_hex(32)
                admin.execute(f"CREATE ROLE {RESTORE_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT PASSWORD '{restore_password}'")
                with psycopg.connect(**params,user=RESTORE_ROLE,password=restore_password) as restore:
                    prefs=exercise_preferences(admin=admin,data=data,restore=restore,admission=admission,session=session,pair=pair,
                        set_observation=set_observation,obs_a=WindowsAccountObservation(SID_A,(1,2),1),
                        obs_b=WindowsAccountObservation(SID_B,(3,4),2),owner_a=owner_a,owner_b=owner_b,data_role=data_role,
                        set_final_observation_loss=set_final_observation_loss)
                from tools.postgresql_knowledge_qa import exercise_knowledge
                prefs.update(exercise_knowledge(admin=admin,params=params,admission=admission,session=session,pair=pair,
                    set_observation=set_observation,obs_a=WindowsAccountObservation(SID_A,(1,2),1),
                    obs_b=WindowsAccountObservation(SID_B,(3,4),2),owner_a=owner_a,owner_b=owner_b,
                    set_final_observation_loss=set_final_observation_loss))
                token,proof=pair()
                require(ask(token,proof)==a,"PG_OWNER_PREF_BIND")
            def denied(operation):
                try: operation()
                except PermissionError: return
                raise RuntimeError("PG_OWNER_ADMISSION_ACCEPTED")
            denied(lambda:admission.current_owner(object()))
            denied(lambda:ask(token,"invalid"))
            # Native logon changes even for the same SID invalidate pairing.
            obs=WindowsAccountObservation(SID_A,(1,3),1)
            denied(lambda:ask(token,proof))
            token,proof=pair()
            require(ask(token,proof)==a,"PG_OWNER_REPAIR_A")
            old_token,old_proof=token,proof
            obs=WindowsAccountObservation(SID_B,(3,4),2)
            denied(lambda:ask(token,proof))
            token,proof=pair()
            require(ask(token,proof)==b,"PG_OWNER_BIND_B")
            denied(lambda:ask(old_token,old_proof))
            require(session.logout(token,proof,revoke=admission.revoke),"PG_OWNER_LOGOUT")
            denied(lambda:ask(token,proof))
            # Durable revoke and revision re-enrollment never revive old binding.
            obs=WindowsAccountObservation(SID_A,(1,4),1)
            token,proof=pair()
            admin.execute("UPDATE system.workspace_owner_enrollments SET active=false,revision=2 WHERE owner_id=%s",(owner_a,))
            denied(lambda:ask(token,proof))
            denied(pair)
            admin.execute("UPDATE system.workspace_owner_enrollments SET active=true,revision=3 WHERE owner_id=%s",(owner_a,))
            denied(lambda:ask(token,proof))
            token,proof=pair()
            require(ask(token,proof)==a,"PG_OWNER_REENROLL")
            # Native observation disappears at final data transaction check;
            # rollback must preserve actual message bytes.
            calls=0
            change_after=4
            denied(lambda:session.run_bound_write(token,proof,
                   lambda binding:guarded(binding, lambda b:repo.update_body(b,message_a,"must roll back"))))
            require(calls==4,"PG_OWNER_FINAL_OBSERVATION_NOT_TESTED")
            change_after=None
            require(ask(token,proof)==a,"PG_OWNER_FINAL_OBSERVATION_ROLLBACK")
            # A real concurrent DB connection cannot revoke between final
            # verification and data commit; lock timeout verifies conflict.
            def locked_write(binding):
                with admission.hold(binding):
                    admin.execute("SET lock_timeout='150ms'")
                    try:
                        admin.execute("UPDATE system.workspace_owner_enrollments SET active=false,revision=4 WHERE owner_id=%s",(owner_a,))
                    except psycopg.errors.LockNotAvailable:
                        pass
                    else: raise RuntimeError("PG_OWNER_MUTATION_NOT_LOCKED")
                    finally: admin.execute("RESET lock_timeout")
                    require(repo.update_body(binding,message_a,"A: temporary owner test")==1,"PG_OWNER_WRITE")
                    require(repo.update_body(binding,message_a,a[0][0])==1,"PG_OWNER_RESTORE_FIXTURE")
            session.run_bound_write(token,proof,locked_write)
            admin.execute("UPDATE system.workspace_owner_enrollments SET active=false,revision=4 WHERE owner_id=%s",(owner_a,))
            denied(lambda:ask(token,proof))
            for con,query in ((auth,"SELECT body FROM data.messages"),
                              (data,"SELECT * FROM system.workspace_owner_enrollments"),
                              (data,"SELECT system.lock_workspace_owner('x',NULL,1)"),
                              (auth,"UPDATE system.workspace_owner_enrollments SET active=true")):
                try: con.execute(query)
                except psycopg.errors.InsufficientPrivilege: pass
                else: raise RuntimeError("PG_OWNER_ROLE_ESCALATION")
            require(data.execute("SELECT count(*) FROM data.messages").fetchone()==(0,),"PG_OWNER_UNSCOPED")
        # Reopen independent auth connection; persistent revision is retained.
        with psycopg.connect(**params,user=AUTH_ROLE,password=password) as reopened:
            row=PgFixtureEnrollmentReader(reopened).lookup(SID_A)
            require(row.owner_id==owner_a and row.revision==4 and row.active is False,"PG_OWNER_PERSISTENCE")

    return prefs if preferences else None
