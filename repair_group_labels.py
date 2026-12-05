"""Remove the exact old UI wrapper from saved group labels, with a backup."""
import argparse
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
from qadam.group_labels import clean_group_label


def changes(connection):
    groups=[]
    for row in connection.execute('SELECT id,name,university FROM campus_groups'):
        cleaned=[clean_group_label(row[1]),clean_group_label(row[2])]
        if cleaned!=list(row[1:]):groups.append((row,cleaned))
    profiles=[]
    for row in connection.execute("SELECT p.id,p.data FROM browser_profiles p JOIN users u ON u.profile_id=p.id WHERE u.role='curator'"):
        data=json.loads(row[1]);updated=dict(data)
        for field in ('university','group'):
            if field in data:updated[field]=clean_group_label(data[field])
        if updated!=data:profiles.append((row,updated))
    return groups,profiles


def repair(database,apply=False):
    database=Path(database).resolve(strict=True)
    with closing(sqlite3.connect(database.as_uri()+'?mode=rw',uri=True)) as connection:
        groups,profiles=changes(connection)
        result={'group_records':len(groups),'curator_profiles':len(profiles),'applied':False}
        if not apply or not (groups or profiles):return result
        folder=database.parent/'backups';folder.mkdir(exist_ok=True)
        target=folder/f'group-labels-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3'
        with closing(sqlite3.connect(target)) as destination:connection.backup(destination)
        connection.execute('BEGIN IMMEDIATE')
        groups,profiles=changes(connection)
        for row,cleaned in groups:
            connection.execute('UPDATE campus_groups SET name=?,university=? WHERE id=?',(*cleaned,row[0]))
        for row,updated in profiles:
            connection.execute('UPDATE browser_profiles SET data=? WHERE id=?',(json.dumps(updated,ensure_ascii=False),row[0]))
        connection.commit()
        result.update(group_records=len(groups),curator_profiles=len(profiles),applied=True,backup=target.name)
        return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,default=Path(os.environ.get('QADAM_DATABASE',Path(__file__).with_name('qadam.sqlite3'))))
    parser.add_argument('--apply',action='store_true',help='Back up and fix exact old wrappers; otherwise only report counts.')
    args=parser.parse_args()
    print(json.dumps(repair(args.database,args.apply)))
