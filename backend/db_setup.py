import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

def create_db():
    # Connect to default 'postgres' database
    try:
        conn = psycopg2.connect(
            dbname='postgres',
            user='postgres',
            password='123456',
            host='localhost',
            port='5432'
        )
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        cur = conn.cursor()
        
        # Check if ai_interview exists
        cur.execute("SELECT 1 FROM pg_catalog.pg_database WHERE datname = 'ai_interview'")
        exists = cur.fetchone()
        if not exists:
            cur.execute('CREATE DATABASE ai_interview')
            print("Database 'ai_interview' created successfully.")
        else:
            print("Database 'ai_interview' already exists.")
            
        cur.close()
        conn.close()
    except Exception as e:
        import traceback
        print("Error creating database:")
        traceback.print_exc()

if __name__ == '__main__':
    create_db()
