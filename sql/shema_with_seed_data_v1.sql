DROP DATABASE IF EXISTS skincare;
CREATE DATABASE skincare
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;
USE skincare;

SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;
SET default_storage_engine = InnoDB;


CREATE TABLE `roles` (
  role_id        INT NOT NULL AUTO_INCREMENT,
  role_name      VARCHAR(20) NOT NULL UNIQUE,
  PRIMARY KEY (role_id)
);


CREATE TABLE `users` (
  user_id         INT NOT NULL AUTO_INCREMENT,
  first_name      VARCHAR(32) NOT NULL,
  last_name       VARCHAR(32) NOT NULL,
  email           VARCHAR(254) NOT NULL UNIQUE,
  is_email_verified BOOLEAN NOT NULL DEFAULT FALSE,
  username        VARCHAR(16) NOT NULL UNIQUE,
  password_hash   VARCHAR(255) NOT NULL,
  role_id         INT NOT NULL,
  is_blocked      BOOLEAN NOT NULL DEFAULT FALSE,
  avatar_url VARCHAR(512) NULL,
  last_active_at DATETIME NULL,
  PRIMARY KEY (user_id),
  FOREIGN KEY (role_id) REFERENCES roles (role_id) ON DELETE RESTRICT,
  CONSTRAINT first_name_length CHECK (CHAR_LENGTH(first_name) >= 2),
  CONSTRAINT last_name_length CHECK (CHAR_LENGTH(last_name) >= 2),
  CONSTRAINT username_length CHECK (CHAR_LENGTH(username) >= 2)
);


CREATE TABLE `user_sessions` (
    user_id INT NOT NULL,
    session_id VARCHAR(64) NOT NULL PRIMARY KEY,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NOT NULL,
    INDEX idx_user_sessions_user_id (user_id),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);


CREATE TABLE `topics` (
  topic_id         INT NOT NULL AUTO_INCREMENT,
  author_id        INT NOT NULL,
  title            VARCHAR(128) NOT NULL,
  content          VARCHAR(8192) NOT NULL,
  created_at       DATETIME NOT NULL DEFAULT NOW(),
  is_private       BOOLEAN NOT NULL DEFAULT FALSE,
  is_locked        BOOLEAN NOT NULL DEFAULT FALSE,
  PRIMARY KEY (topic_id),
  FOREIGN KEY (author_id) REFERENCES users (user_id) ON DELETE RESTRICT,
  CONSTRAINT title_length CHECK (CHAR_LENGTH(title) >= 16),
  CONSTRAINT topics_content_length CHECK (CHAR_LENGTH(content) >= 32)
);


CREATE TABLE `replies` (
  reply_id         INT NOT NULL AUTO_INCREMENT,
  topic_id         INT NOT NULL,
  author_id        INT NOT NULL,
  content          VARCHAR(8192) NOT NULL,
  created_at       DATETIME NOT NULL DEFAULT NOW(),
  PRIMARY KEY (reply_id),
  FOREIGN KEY (topic_id) REFERENCES topics (topic_id) ON DELETE CASCADE, 
  FOREIGN KEY (author_id) REFERENCES users (user_id) ON DELETE RESTRICT,
  CONSTRAINT replies_content_length CHECK (CHAR_LENGTH(content) >= 2)
);


CREATE TABLE `reply_votes` (
  user_id            INT NOT NULL,
  reply_id           INT NOT NULL,
  vote               TINYINT NOT NULL,
  PRIMARY KEY (user_id, reply_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE,
  FOREIGN KEY (reply_id) REFERENCES replies (reply_id) ON DELETE CASCADE,
  CONSTRAINT vote_value CHECK (vote IN (1, -1))
);


CREATE TABLE `best_replies` (
  topic_id           INT NOT NULL,
  reply_id           INT NOT NULL,
  PRIMARY KEY (topic_id),
  FOREIGN KEY (topic_id) REFERENCES topics (topic_id) ON DELETE CASCADE,
  FOREIGN KEY (reply_id) REFERENCES replies (reply_id) ON DELETE CASCADE
);


CREATE TABLE `topic_members` (
  topic_id          INT NOT NULL,
  user_id           INT NOT NULL,
  PRIMARY KEY (topic_id, user_id),
  FOREIGN KEY (topic_id) REFERENCES topics (topic_id) ON DELETE CASCADE,
  FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE `pending_registrations` (
    registration_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    first_name VARCHAR(32) NOT NULL,
    last_name VARCHAR(32) NOT NULL,
    email VARCHAR(254) NOT NULL UNIQUE,
    username VARCHAR(16) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_sent_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NOT NULL
);

CREATE TABLE `password_reset_tokens` (
    user_id INT NOT NULL,
    token_hash VARCHAR(64) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NOT NULL,

    PRIMARY KEY (user_id),
    UNIQUE KEY (token_hash),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

INSERT INTO `roles` (role_id, role_name)
VALUES
    (1, 'owner'),
  (2, 'admin'),
  (3, 'moderator'),
  (4, 'user');


INSERT INTO `users` (user_id, first_name, last_name, email, is_email_verified, username, password_hash, role_id, is_blocked, avatar_url)
VALUES 
  (1, 'Aleksandar', 'Shunev', 'shunev@example.com', TRUE, 'a7shunev', '$argon2id$v=19$m=65536,t=3,p=4$m7FPQ/feiQnY4fIU0oyRbg$P6gG1dgGZt91ujMF4yvU/D609UplHGT7qe5gdbzsle4', 2, FALSE, 'https://res.cloudinary.com/vxist3ju/image/upload/v1796396074/skincare-forum/avatar-1.jpg'),
  (2, 'Sophia', 'Sotirova', 'skincare_master@example.com', TRUE, 'sophia_92820', '$argon2id$v=19$m=65536,t=3,p=4$q6FvQ6xtZIm7dOaovTCkUg$VtxD7MVpGXKJpMH4oHMW/fLRvyGybIkbRqguPJt2ICg', 1, FALSE,'https://res.cloudinary.com/vxist3ju/image/upload/v1796396106/skincare-forum/avatar-2.jpg'),
  (3, 'Stoyan', 'Mezinov', 'mezinov@example.com', TRUE, 's.mezinov', '$argon2id$v=19$m=65536,t=3,p=4$4JtJZcUDVI6CKDC7NrxtQw$MHhOdqeeUpJ2D58z9cLVrg3I9Qj3NhsIe+1ssRtndrI', 2, FALSE,'https://res.cloudinary.com/vxist3ju/image/upload/v1796396130/skincare-forum/avatar-3.jpg'),
  (4, 'Tsvetozar', 'Cherkezov', 'zarko@example.com', TRUE, 'zarko123', '$argon2id$v=19$m=65536,t=3,p=4$aqSewMTT+FaJQB+2pTrmUA$HMU7PgkKI8EMZPSGbYpaaScyxRj0A2/mbO4xqIaPKxg', 4, FALSE, NULL),
  (5, 'Nora',  'Andonova',  'nora_a@example.com', TRUE,  'nora',  '$argon2id$v=19$m=65536,t=3,p=4$kZ2S2fDsXupG3A3rBSCfgA$FUOCyGo25Te+/3imIUw8DU8ENS3AmGkZnuTwQ7laMeo', 4, FALSE, NULL),
  (6, 'Petar',  'Georgiev', 'petar@example.com', TRUE,  'petar_g',   '$argon2id$v=19$m=65536,t=3,p=4$jmO7KiSO53wdikRLGSBK6g$cKmkK4dPc6JtA1QcxaDG5f5y7moolrs5Z4AE5VoT840', 4, FALSE, NULL),
  (7, 'Konstantin',  'Valchanov',   'koko@example.com', TRUE,  'koko',   '$argon2id$v=19$m=65536,t=3,p=4$VQBLjuOiWGlpe7WAr+dKyw$npRKYH6Xnu+GNxaBzCR1WNlTz/Ipfpoxw2uvokf8LGk', 4, FALSE, NULL),
  (8, 'Spam',   'Bot',      'spam@example.com', TRUE,   'spammer',   '$argon2id$v=19$m=65536,t=3,p=4$ymdX/r1cg26DxoYBtRThbw$Fw74oei8I5DvZhaqLJbUOHhz0z6Z1Xn0P9K72HzFpfQ', 4, TRUE, NULL),
  (9, 'Nikola', 'Petrov',   'nikola@example.com', TRUE, 'nikola_mod','$argon2id$v=19$m=65536,t=3,p=4$5/RNCkJJneTm2Tfwa69aYw$er0n2zVC+Gs1WX30ueHY9h8f4sO8mrX8IBogE2Qj6dY', 3, FALSE, NULL);


INSERT INTO `topics` (topic_id, author_id, title, content, is_private)
VALUES
  (1, 2, 'Which are the best 2026 advent calendars?', 'Hi guys, please recommend the best advent calendar this year, I want a mix of skincare and makeup with a variety of brands.', FALSE),
  (2, 1, 'Best LED masks for anti-age?', 'I am in the market for a new LED mask, I am 34 with combo skin, currently looking into the DDG one, please share your recommendations.', FALSE),
  (3, 3, 'Tretinoin side effects', 'I have just started tretinoin, I am on week 2 but my skin started peeling, is this normal?', FALSE),
  (4, 4, 'Number one eye cream', 'Hi group, can you please share your number one eye cream, I am in the market for one that will hide my undereye bags and fine lines.', FALSE),
  (5, 4, 'European SPF protection', 'Hi group, I am going on a trip to Europe in two weeks and I want to get a hold of great SPF I cannot get in the States, please give me your best ones!', TRUE);
  


INSERT INTO `replies` (reply_id, topic_id, author_id, content)
VALUES
  (1, 1, 2, 'The SpaceNK one is just as great as previous years!'),
  (2, 2, 1, 'Quite happy with the Shark one, it was recommended by Caroline Hirons, too.'),
  (3, 1, 3, 'I got the Harrods one and it is really nice.'),
  (4, 3, 4, 'How often are you using tret? Did you start with sandwich method?'),
  (5, 4, 2, 'The AOS one is really good.'),
  (6, 2, 6, 'I use the Omnilux and am quite happy with the results.'),
  (7, 2, 3, 'Currently using CurrentBody 2, it has shown tremendous results with my collagen production.'),
  (8, 1, 4, 'Lookfantastic is great value for money, and their beauty chest too.'),
  (9, 4, 3, 'I do not believe eye cream is necessary, it is just moisturizer for your eyes.'),
  (10, 1, 5, 'Did you see the SKIMS one? She is having a laugh!'),
  (11, 3, 3, 'Tretinoin is not really good for everyone, perhaps you might want to try over-the-counter retinal instead.'),
  (12, 2, 3, '+ for Shark, been using it since last year.'),
  (13, 5, 2, 'Have you tried any Korean SPF, they are on par with the European ones.'),
  (14, 5, 1, 'No, European are far superior than Korean and US-based SPF. The Australian are the best ones though.'),
  (15, 4, 1, 'Quite happy with Autocorrect, it has a pearly finish and giving that instant gratification xxx'),
  (16, 5, 3, 'Of course the best one is LRP Anthelios UVMune 400 but make sure you are getting the European version, it is not the same as in the States.'),
  (17, 4, 2, 'Really really enjoy the Medik8 Eyelift Peptides.');
  


INSERT INTO `reply_votes` (user_id, reply_id, vote)
VALUES 
  (1, 1, 1),
  (2, 3, -1),
  (3, 2, 1),
  (4, 1, 1);


-- best replies are voted by the author of the topic
INSERT INTO `best_replies` (topic_id, reply_id)
VALUES
  (1, 3),
  (2, 2);


-- test the private topic members
INSERT INTO `topic_members` (topic_id, user_id) VALUES
  (5, 3),
  (5, 2);

-- ===== More sample data (person C) =====
INSERT INTO `topics` (topic_id, author_id, title, content, created_at, is_private, is_locked)
VALUES
  (6, 5, 'Is double cleansing really necessary?', 'I have oily skin and I am wondering if the oil cleanser plus gel cleanser routine is worth the extra time. What do you think?', NOW() - INTERVAL 14 DAY, FALSE, FALSE),
  (7, 6, 'Best moisturiser for dry winter skin', 'My cheeks get tight and flaky every winter, even with my usual cream. Which moisturiser got you through the cold months?', NOW() - INTERVAL 12 DAY, FALSE, FALSE),
  (8, 7, 'Vitamin C serum: morning or night?', 'I just bought my first vitamin C serum and I cannot decide when to use it. Does the time of day make a difference?', NOW() - INTERVAL 11 DAY, FALSE, FALSE),
  (9, 4, 'Retinol and sensitive skin routine', 'I would like to try retinol but my skin gets red very easily. How should I introduce it without wrecking my barrier?', NOW() - INTERVAL 9 DAY, FALSE, FALSE),
  (10, 3, 'Hyaluronic acid on damp or dry skin?', 'Some people say hyaluronic acid must go on wet skin and others say it dries out your face. What has worked for you?', NOW() - INTERVAL 8 DAY, FALSE, FALSE),
  (11, 4, 'Budget skincare that actually works', 'Skincare gets expensive quickly. Share your best affordable products that really made a difference for your skin.', NOW() - INTERVAL 7 DAY, FALSE, FALSE),
  (12, 2, 'Winter routine check-in thread', 'Let us use this thread to share how our routines are changing with the cold weather. This thread is now closed.', NOW() - INTERVAL 6 DAY, FALSE, TRUE),
  (13, 5, 'Anyone tried the Korean 10 step routine?', 'I keep seeing the ten step Korean routine everywhere. Is it worth the time, or is it just a marketing trick?', NOW() - INTERVAL 4 DAY, FALSE, FALSE),
  (14, 6, 'Secret Santa skincare gift ideas', 'Let us plan a small skincare Secret Santa in this private group. Please share your wishlist and your budget.', NOW() - INTERVAL 3 DAY, TRUE, FALSE),
  (15, 7, 'Planning a Black Friday skincare haul', 'Private thread for a shared Black Friday list, so we can compare prices and avoid buying the same things twice.', NOW() - INTERVAL 2 DAY, TRUE, FALSE);

INSERT INTO `replies` (reply_id, topic_id, author_id, content, created_at)
VALUES
  (18, 6, 6, 'Yes if you wear SPF or makeup every day, the oil cleanser removes it properly.', NOW() - INTERVAL 14 DAY + INTERVAL 3 HOUR),
  (19, 6, 3, 'I skip it in the morning and only double cleanse in the evening.', NOW() - INTERVAL 14 DAY + INTERVAL 7 HOUR),
  (20, 6, 4, 'A good balm cleanser is enough for me, no second step needed.', NOW() - INTERVAL 13 DAY + INTERVAL 2 HOUR),
  (21, 7, 4, 'Try a ceramide cream, it saved my skin last winter.', NOW() - INTERVAL 12 DAY + INTERVAL 4 HOUR),
  (22, 7, 2, 'Layer a hyaluronic serum under the cream and seal it with a thin balm.', NOW() - INTERVAL 12 DAY + INTERVAL 9 HOUR),
  (23, 7, 7, 'Vaseline on top at night, cheap and it works!', NOW() - INTERVAL 11 DAY + INTERVAL 1 HOUR),
  (24, 8, 2, 'Morning, under your SPF. It adds extra protection against free radicals.', NOW() - INTERVAL 11 DAY + INTERVAL 3 HOUR),
  (25, 8, 5, 'I use it at night because it makes my skin tingle in the morning.', NOW() - INTERVAL 11 DAY + INTERVAL 8 HOUR),
  (26, 9, 3, 'Start twice a week with a low strength and buffer it with moisturiser.', NOW() - INTERVAL 9 DAY + INTERVAL 2 HOUR),
  (27, 9, 4, 'Retinal worked better for me than retinol, much less irritation.', NOW() - INTERVAL 9 DAY + INTERVAL 6 HOUR),
  (28, 9, 2, 'Patch test first and never combine it with acids in the same evening.', NOW() - INTERVAL 8 DAY + INTERVAL 1 HOUR),
  (29, 10, 6, 'Always on damp skin, otherwise it can pull moisture out of your face.', NOW() - INTERVAL 8 DAY + INTERVAL 2 HOUR),
  (30, 10, 5, 'Damp skin and then lock it in with a cream straight away.', NOW() - INTERVAL 8 DAY + INTERVAL 5 HOUR),
  (31, 11, 7, 'The Ordinary and Cerave are my go-to brands, great value.', NOW() - INTERVAL 7 DAY + INTERVAL 3 HOUR),
  (32, 11, 5, 'Pharmacy brands are underrated, look at La Roche-Posay minis.', NOW() - INTERVAL 7 DAY + INTERVAL 6 HOUR),
  (33, 11, 6, 'A simple cleanser, moisturiser and SPF is all you really need.', NOW() - INTERVAL 6 DAY + INTERVAL 2 HOUR),
  (34, 12, 4, 'Still wearing SPF every day, even when it is cloudy and cold.', NOW() - INTERVAL 6 DAY + INTERVAL 4 HOUR),
  (35, 12, 5, 'Same here, I switched to a richer SPF for the winter months.', NOW() - INTERVAL 6 DAY + INTERVAL 9 HOUR),
  (36, 13, 4, 'Ten steps is too much, I cut it down to five and my skin is happier.', NOW() - INTERVAL 4 DAY + INTERVAL 3 HOUR),
  (37, 14, 2, 'I would love a nice lip balm and a sheet mask set.', NOW() - INTERVAL 3 DAY + INTERVAL 2 HOUR),
  (38, 14, 4, 'Count me in, my budget is around 25 euro.', NOW() - INTERVAL 3 DAY + INTERVAL 5 HOUR),
  (39, 15, 6, 'Black Friday is the perfect time, let us make a shared list.', NOW() - INTERVAL 2 DAY + INTERVAL 3 HOUR),
  (40, 1, 7, 'The Douglas one has some good full size products this year.', NOW());

INSERT INTO `reply_votes` (user_id, reply_id, vote)
VALUES
  (5, 1, 1),
  (6, 1, 1),
  (7, 3, 1),
  (5, 3, 1),
  (1, 5, 1),
  (3, 5, 1),
  (4, 6, 1),
  (2, 6, 1),
  (5, 7, 1),
  (6, 7, -1),
  (7, 9, -1),
  (4, 9, -1),
  (2, 10, -1),
  (6, 11, -1),
  (4, 14, -1),
  (2, 16, 1),
  (4, 16, 1),
  (7, 17, 1),
  (3, 17, 1),
  (2, 18, 1),
  (3, 18, 1),
  (5, 21, 1),
  (2, 21, 1),
  (6, 22, 1),
  (5, 22, 1),
  (3, 24, 1),
  (4, 24, 1),
  (7, 26, 1),
  (6, 26, 1),
  (3, 29, 1),
  (7, 29, 1),
  (2, 31, 1),
  (4, 31, 1),
  (5, 33, -1),
  (2, 36, 1),
  (3, 36, 1),
  (5, 38, 1),
  (6, 38, 1),
  (7, 39, 1),
  (5, 28, 1);

INSERT INTO `best_replies` (topic_id, reply_id)
VALUES
  (6, 18),
  (7, 21),
  (9, 26),
  (10, 29);

INSERT INTO `topic_members` (topic_id, user_id)
VALUES
  (14, 2),
  (14, 5),
  (14, 4),
  (15, 6),
  (15, 4);