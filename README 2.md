# Budget (EveryDollar style) – Home Assistant add-on

Zero-based monthly budget, expense entry with categories, recurring items and reports.
Data lives in the `budget` database on your MariaDB add-on.

## Install
1. Copy this whole `everydollar` folder into your Home Assistant **addons** share
   (Samba share `addons`, or `/addons` via the SSH add-on).
2. Settings -> Add-ons -> Add-on Store -> ⋮ (top right) -> **Check for updates**.
3. Open **Budget (EveryDollar style)** under *Local add-ons* -> **Install**.
4. In **Configuration**, set `db_password` to the password you gave the `budget` user in the MariaDB add-on. Save.
5. **Start**, turn on **Show in sidebar**, then open it from the sidebar.

Tables are created and default categories seeded on first start (see `schema.sql`).
