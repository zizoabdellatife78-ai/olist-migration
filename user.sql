CREATE USER 'etl_reader'@'localhost' IDENTIFIED BY 'ChangeMe1!';
GRANT SELECT ON olist_raw.* TO 'etl_reader'@'localhost';
SHOW GRANTS FOR 'etl_reader'@'localhost';