-- 테이블 삭제
DROP TABLE IF EXISTS media_news;
DROP TABLE IF EXISTS media;

CREATE TABLE media (
    id INTEGER PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    point INTEGER NOT NULL,
    recent INTEGER
);

CREATE TABLE media_news (
    id SERIAL PRIMARY KEY,
    m_id INTEGER NOT NULL,
    o_id INTEGER NOT NULL,
    title VARCHAR(255) NOT NULL,
    url VARCHAR(255) NOT NULL,
    image_url VARCHAR(255),
    recent INTEGER NOT NULL,

    -- 외래키 제약조건
    FOREIGN KEY (m_id) REFERENCES media(id)
);

INSERT INTO media
VALUES (52, 'YTN', 2, NULL);

select *
from media;

