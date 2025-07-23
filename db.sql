-- 테이블 삭제
DROP TABLE IF EXISTS headlines_topic;
DROP TABLE IF EXISTS headlines;
DROP TABLE IF EXISTS summary_topic;
DROP TABLE IF EXISTS summary_description;
DROP TABLE IF EXISTS summary;
DROP TABLE IF EXISTS media_news;
DROP TABLE IF EXISTS media;

CREATE TABLE media (
    id INTEGER PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    point INTEGER NOT NULL,
    recent BIGINT
);

CREATE TABLE media_news (
    id SERIAL PRIMARY KEY,
    m_id INTEGER NOT NULL,
    o_id BIGINT NOT NULL,
    title VARCHAR(255) NOT NULL,
    url VARCHAR(255) NOT NULL,
    image_url VARCHAR(255),
    recent BIGINT NOT NULL,

    FOREIGN KEY (m_id) REFERENCES media(id),
    UNIQUE (m_id, o_id)
);

CREATE TABLE headlines (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL UNIQUE,
    queue VARCHAR(255) default 'READY',
    created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE headlines_topic (
    id SERIAL PRIMARY KEY,
    headline_id BIGINT NOT NULL,
    name VARCHAR(255) NOT NULL,
    url VARCHAR(255) NOT NULL,

    FOREIGN KEY (headline_id) REFERENCES headlines(id) ON DELETE CASCADE
);

CREATE TABLE summary (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL UNIQUE,
    queue VARCHAR(255) default 'READY',
    created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE summary_description (
    id SERIAL PRIMARY KEY,
    s_id BIGINT NOT NULL UNIQUE,
    summary_conservative TEXT NOT NULL,
    summary_moderate TEXT NOT NULL,
    summary_progressive TEXT NOT NULL,
    created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (s_id) REFERENCES summary(id) ON DELETE CASCADE
);

CREATE TABLE summary_topic (
    id SERIAL PRIMARY KEY,
    s_id BIGINT NOT NULL,
    n_id BIGINT NOT NULL,

    FOREIGN KEY (s_id) REFERENCES summary(id) ON DELETE CASCADE,
    FOREIGN KEY (n_id) REFERENCES media_news(id) ON DELETE CASCADE,
    UNIQUE (s_id, n_id) -- 같은 주제에 같은 기사가 중복으로 들어가는 것을 방지
);

INSERT INTO media (id, name, point) VALUES (028, '한겨레', 0) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (032, '경향신문', 0) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (437, 'JTBC', 1) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (001, '연합뉴스', 1) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (214, 'MBC', 1) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (052, 'YTN', 2) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (056, 'KBS', 2) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (055, 'SBS', 2) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (025, '중앙일보', 3) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (469, '한국일보', 3) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (023, '조선일보', 4) ON CONFLICT (id) DO NOTHING;
INSERT INTO media (id, name, point) VALUES (020, '동아일보', 4) ON CONFLICT (id) DO NOTHING;

select * from media;

select * from media_news;

select n.id, n.title, m.point
from media_news as n, media as m
where n.m_id = m.id and n.id = 169;

select * from headlines;

select * from headlines_topic;

select * from summary;

select * from summary_description;

select * from summary_topic;

select n.id, n.m_id, m.point, n.title
from media_news as n, media as m
where n.m_id = m.id;

select m.name as 언론사, title as 제목, url as 링크, image_url as 이미지, n.recent as 시간
from media_news as n, media as m
where m.id = n.m_id;

select s.name, d.summary_conservative as "보수적 관점", d.summary_moderate as "중도 관점",  d.summary_progressive as "진보적 관점"
from summary as s, summary_description as d
where s.id = d.s_id and s.id = 2;
