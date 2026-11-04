import sqlite3
db = sqlite3.connect('runs.db')
for row in db.execute('select id, passed, attempts, task from runs'):
    print(row)
print('Total passed:', db.execute('select count(*) from runs where passed=1').fetchone()[0])