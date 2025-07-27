-- 테이블 삭제
DROP TABLE IF EXISTS headlines_topic;
DROP TABLE IF EXISTS headlines;
DROP TABLE IF EXISTS summary_topic;
DROP TABLE IF EXISTS summary_description;
DROP TABLE IF EXISTS summary;
DROP TABLE IF EXISTS media_news;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS media;

CREATE TABLE media (
    id INTEGER PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    point INTEGER NOT NULL,
    recent BIGINT
);

CREATE TABLE categories (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    code VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE media_news (
    id SERIAL PRIMARY KEY,
    m_id INTEGER NOT NULL,
    o_id BIGINT NOT NULL,
    c_id INTEGER NOT NULL,
    title VARCHAR(255) NOT NULL,
    url VARCHAR(255) NOT NULL,
    image_url VARCHAR(255),
    recent BIGINT NOT NULL,
    used bool DEFAULT FALSE,

    FOREIGN KEY (m_id) REFERENCES media(id),
    FOREIGN KEY (c_id) REFERENCES categories(id),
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
    display_id BIGINT NOT NULL,
    c_id INTEGER NOT NULL,
    name VARCHAR(255) NOT NULL UNIQUE,
    queue VARCHAR(255) default 'READY',
    created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    liked INTEGER DEFAULT 0,
    watched INTEGER DEFAULT 0,

    FOREIGN KEY (c_id) REFERENCES categories(id)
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
    UNIQUE (s_id, n_id)
);

-- CREATE TABLE summary_likes (
--     id SERIAL PRIMARY KEY,
--     u_id INTEGER NOT NULL,
--     s_id INTEGER NOT NULL,
--     created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
--
--     FOREIGN KEY (u_id) REFERENCES users(id) ON DELETE CASCADE,
--     FOREIGN KEY (s_id) REFERENCES summary(id) ON DELETE CASCADE,
--
--     -- 유저당 하나의 summary에 대해 한 번만 좋아요 가능
--     UNIQUE(u_id, s_id)
-- );

-- === media_news 테이블 인덱스 ===
CREATE INDEX idx_media_news_m_id ON media_news(m_id);
CREATE INDEX idx_media_news_c_id ON media_news(c_id);
CREATE INDEX idx_media_news_recent ON media_news(recent);

-- === summary 테이블 인덱스 ===
CREATE INDEX idx_summary_queue ON summary(queue);

-- === headlines 테이블 인덱스 ===
CREATE INDEX idx_headlines_queue ON headlines(queue);

-- === summary_topic 테이블 인덱스 ===
CREATE INDEX idx_summary_topic_s_id ON summary_topic(s_id);
CREATE INDEX idx_summary_topic_n_id ON summary_topic(n_id);

-- === headlines_topic 테이블 인덱스 ===
CREATE INDEX idx_headlines_topic_headline_id ON headlines_topic(headline_id);

-- === summary_likes 테이블 인덱스 ===
-- CREATE INDEX idx_user_likes_user_id ON user_likes(user_id);
-- CREATE INDEX idx_user_likes_summary_id ON user_likes(summary_id);

INSERT INTO media (id, name, point) VALUES
    (028, '한겨레', 0),
    (032, '경향신문', 0),
    (437, 'JTBC', 1),
    (001, '연합뉴스', 1),
    (214, 'MBC', 1),
    (052, 'YTN', 2),
    (056, 'KBS', 2),
    (055, 'SBS', 2),
    (025, '중앙일보', 3),
    (469, '한국일보', 3),
    (023, '조선일보', 4),
    (020, '동아일보', 4)
ON CONFLICT (id) DO NOTHING;

INSERT INTO categories (name, code) VALUES
    ('정치', '100'),
    ('경제', '101'),
    ('사회', '102'),
    ('생활/문화', '103'),
    ('IT/과학', '105'),
    ('세계', '104')
ON CONFLICT (code) DO NOTHING;

select * from media;

select * from media_news;

-- update media_news set used = false;

select * from categories;

select n.id, n.title, m.point
from media_news as n, media as m
where n.m_id = m.id and n.id = 36;

select * from headlines;

select * from headlines_topic;

select * from summary order by id;

select * from summary_description;

select * from summary_topic;

select n.id, n.m_id, m.point, n.title
from media_news as n, media as m
where n.m_id = m.id;

select m.name as 언론사, c.name as 카테고리, title as 제목, url as 링크, image_url as 이미지, n.recent as 시간
from media_news as n, media as m, categories as c
where m.id = n.m_id and c.id = n.c_id and n.used = FALSE;

select s.name as "기사 제목", d.summary_conservative as "보수적 관점", d.summary_moderate as "중도 관점",  d.summary_progressive as "진보적 관점"
from summary as s, summary_description as d
where s.id = d.s_id and s.id = 1;

update summary
set queue = 'READY'
where id = 13;
