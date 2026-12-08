"""Migration-job-only command: create schema and a restricted application role."""
import os
from psycopg import connect,sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo
from production.database import migrate

if __name__=='__main__':
    owner=os.environ['DATABASE_URL']
    app=conninfo_to_dict(os.environ['APP_DATABASE_URL'])
    name=app['user']
    if name!='rn_app': raise RuntimeError('Only the restricted rn_app role may be provisioned')
    # Create the application DB as its owner. Cloud SQL's API-created database
    # would otherwise be owned by postgres, preventing least-privilege migrations.
    with connect(make_conninfo(owner,dbname='postgres'),autocommit=True) as conn:
        row=conn.execute('SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s',(app['dbname'],)).fetchone()
        current=conn.execute('SELECT current_user').fetchone()[0]
        if row is None:
            conn.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(app['dbname']),sql.Identifier(current)))
        elif row[0]!=current:
            raise RuntimeError('Existing application DB has a different owner; refusing to alter ownership implicitly')
    owner=make_conninfo(owner,dbname=app['dbname'])
    migrate(owner)
    with connect(owner) as conn:
        if not conn.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(name,)).fetchone():
            conn.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(name),sql.Literal(app['password'])))
        else:
            # No implicit password rotation during a migration/redeploy.
            print('Application role already exists; password rotation is a separate operation')
        role=sql.Identifier(name)
        conn.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(app['dbname']),role))
        conn.execute('REVOKE CREATE ON SCHEMA public FROM PUBLIC')
        conn.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(role))
        conn.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO {}').format(role))
        conn.execute(sql.SQL('REVOKE INSERT,UPDATE,DELETE ON schema_migrations FROM {}').format(role))
        conn.execute(sql.SQL('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO {}').format(role))
    print('Migration and least-privilege application grants complete')
