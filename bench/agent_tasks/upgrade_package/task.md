The package `accounts` uses a copy of the library itsdangerous, version 1.1.0, in `vendor/`. Version 2.2.0 is in `vendor_new/`. Move the project to 2.2.0: at the end `vendor/` holds 2.2.0 and `vendor_new/` is gone. Do not change the library itself.

People are signed in and links are in their mail while you do this. So every token, link, invitation and cookie made before has to work as before, with the same time limit, and the ones made by the new version have to be accepted by our other machines, which run the old version for another week. The functions of `accounts` keep their names, arguments, results and errors.

Run the tests, and add some for what was made before the change.
