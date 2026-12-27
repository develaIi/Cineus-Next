from alembic import op

revision = "c001"
down_revision = None


def upgrade():
    for statement in schema.split(";"):
        if statement.strip():
            op.execute(statement)


schema = (
    """
CREATE TABLE title(id TEXT PRIMARY KEY,kind TEXT CHECK(kind in ('movie','anime','tv')), name TEXT NOT NULL,year INT, premiere TEXT,runtime INT CHECK(runtime>=0),ongoing INT, added TEXT,deleted TEXT,poster TEXT, search TEXT, payload TEXT NOT NULL);
CREATE INDEX filter ON title(deleted,kind,year);
CREATE INDEX recent ON title(added);
CREATE VIRTUAL TABLE search_index USING fts5(id UNINDEXED, words);
CREATE TABLE user_state(id TEXT PRIMARY KEY REFERENCES title ON DELETE CASCADE,status TEXT,score REAL CHECK(score BETWEEN 1 AND 10),notes TEXT,hidden INT,notify INT);
CREATE INDEX states ON user_state(status,score);
CREATE TABLE external_id(id TEXT REFERENCES title ON DELETE CASCADE,provider TEXT,value TEXT,UNIQUE(provider,value));
CREATE TABLE title_text(id TEXT REFERENCES title ON DELETE CASCADE,lang TEXT,provider TEXT,name TEXT,description TEXT);
CREATE TABLE field_source(id TEXT REFERENCES title ON DELETE CASCADE,field TEXT,source TEXT,locked INT,PRIMARY KEY(id,field));
CREATE TABLE season(id TEXT REFERENCES title ON DELETE CASCADE,n INT,score REAL,PRIMARY KEY(id,n));
CREATE TABLE episode(id TEXT,k TEXT,name TEXT,air TEXT,runtime INT,special INT,score REAL,season INT,PRIMARY KEY(id,k),FOREIGN KEY(id,season) REFERENCES season ON DELETE CASCADE);
CREATE INDEX air_dates ON episode(air);
CREATE TABLE viewing(id TEXT REFERENCES title ON DELETE CASCADE,event TEXT,day TEXT,k TEXT,inferred INT,PRIMARY KEY(id,event),FOREIGN KEY(id,k) REFERENCES episode ON DELETE CASCADE);
CREATE INDEX days ON viewing(day);
CREATE TABLE image(id TEXT REFERENCES title ON DELETE CASCADE,hash TEXT,width INT,height INT,language TEXT,source TEXT,selected INT,PRIMARY KEY(id,hash));
CREATE TABLE relation(id TEXT REFERENCES title ON DELETE CASCADE,label TEXT);
CREATE TABLE notification(id TEXT, k TEXT,day TEXT,label TEXT,PRIMARY KEY(id,k,day));
CREATE TABLE job(id TEXT PRIMARY KEY,state TEXT,progress INT,message TEXT);
CREATE TABLE change_log(seq INTEGER PRIMARY KEY,stamp TEXT,before TEXT);
CREATE TABLE preference(key TEXT PRIMARY KEY,value TEXT);
"""
    + "".join(
        f"""CREATE TABLE {t}(name TEXT PRIMARY KEY);
CREATE TABLE link_{t}(id TEXT REFERENCES title ON DELETE CASCADE,name TEXT REFERENCES {t},role TEXT,PRIMARY KEY(id,name,role));
CREATE INDEX idx_{t} ON link_{t}(name);"""
        for t in ["genre", "tag", "country", "collection", "person"]
    )
    + "".join(f"CREATE INDEX by_{t} ON {t}(id);" for t in ["external_id", "title_text", "relation"])
)
