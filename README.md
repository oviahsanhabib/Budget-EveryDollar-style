# Budget-EveryDollar-style
Zero-based monthly budget, expense entry with categories, recurring items and reports. Data lives in the budget database on your MariaDB add-on.

Install
Copy this whole everydollar folder into your Home Assistant addons share (Samba share addons, or /addons via the SSH add-on).
Settings -> Add-ons -> Add-on Store -> ⋮ (top right) -> Check for updates.
Open Budget (EveryDollar style) under Local add-ons -> Install.
In Configuration, set db_password to the password you gave the budget user in the MariaDB add-on. Save.
Start, turn on Show in sidebar, then open it from the sidebar.
Tables are created and default categories seeded on first start (see schema.sql).
