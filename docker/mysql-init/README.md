# Database import for Docker

Put your MySQL backup here as a `.sql` file (for example `01-campus_ai.sql`). The MySQL container
imports every `.sql` file in this folder **once**, the first time it starts with an empty data volume.

```sh
cp ~/campus_ai-backup.sql docker/mysql-init/01-campus_ai.sql
```

`.sql` files in this folder are ignored by Git (they contain personal data and password hashes).
To import again from scratch you would have to delete the `campus-ai_mysql-data` volume — that
erases the Docker copy of the database, so only do it on purpose. Your local MySQL is never touched.
