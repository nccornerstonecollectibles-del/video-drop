# Getting Marketplace alerts to CardHound

Facebook watches for new listings. Your phone or email passes the alert to CardHound. CardHound never touches Facebook.
None of this has been tried on a real alert yet. Menu names come from outside guides and may differ on your phone.

## First: save the searches (5 minutes)
In Marketplace, set Kannapolis, 40 miles, $150 to $300. Search "pokemon collection", "pokemon binder" and "pokemon lot".
Save each one with alerts on, and allow Facebook notifications in your phone's settings.

## Way 1: Facebook emails (2 minutes, try this first)
1. On a computer: Settings & privacy > Settings > Notifications > Marketplace. Turn on Email if it is there.
2. In the same Notifications area, open Email and set the frequency to All.
3. Your Facebook account must use the business Gmail, or forward those emails to it.

## Way 2: local groups by email
1. In Facebook, search Groups for "Pokemon Charlotte", "Pokemon Concord" and "Cabarrus buy sell trade". Join two or three active ones.
2. In each: Joined > Manage notifications > All posts.
3. Email frequency must be All, as in Way 1. Busy groups send a lot of email, so make a Gmail label for them.

## Way 3, iPhone (iOS 27)
1. Shortcuts > new shortcut > add the trigger "When I receive a notification" > choose Facebook.
2. Filter: the text contains "Marketplace" or "listing". Match the wording of a real alert.
3. Add the action Send Email: to the business Gmail, subject `CARDHOUND ALERT`, body = the notification. Turn off the option to show it first.
4. Turn off "Confirm Before Run" and allow it to run while locked.
5. Test it with the phone locked. Guides disagree on whether iPhone sends email without a tap.
   If it stops to ask, replace Send Email with Append to Text File, saved in Dropbox as `cardhound-alerts.txt`, one alert per line.
   Dropbox is already connected to CardHound. This is also untested.

## Way 3, Android (MacroDroid)
1. Install MacroDroid and give it notification access. It can then read notifications, so choose only Facebook in the next step.
2. Trigger: Notification Received > Facebook > text contains "Marketplace" or "listing". Turn on "prevent multiple triggers".
3. Action: Send Email to the business Gmail, subject `CARDHOUND ALERT`, body `{not_title} {notification}`.
   Add the Gmail account under MacroDroid's settings first.

## Last: connect the business Gmail
Connect it at https://claude.ai/customize/connectors, then tell CardHound. CardHound reads only the alerts.
