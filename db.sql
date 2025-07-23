-- 테이블 삭제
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

INSERT INTO media (id, name, point) VALUES (52, 'YTN', 2)
ON CONFLICT (id) DO NOTHING;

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

select * from media_news where id = 10;

select n.id, n.m_id, m.point, n.title
from media_news as n, media as m
where n.m_id = m.id;

select m.name as 언론사, title as 제목, url as 링크, image_url as 이미지
from media_news as n, media as m
where m.id = n.m_id;

