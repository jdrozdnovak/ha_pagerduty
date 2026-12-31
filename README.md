# PagerDuty Integration for Home Assistant

[![GitHub Release][releases-shield]][releases]
[![License][license-shield]](LICENSE)
[![Project Maintenance][maintenance-shield]][user_profile]

A custom integration for [Home Assistant](https://www.home-assistant.io) that connects to PagerDuty, providing insights and controls over incidents and on-call schedules.

## Features

- Monitor PagerDuty services and incidents.
- View the on-call schedule of the API key owner, as a calendar.
- View assigned incident counts and their details.
- Support for multiple PagerDuty teams.
- Several PagerDuty accounts side by side, for example a company and a personal one, each with its own API key.
- Trigger an incident on a service with a notify action.

## PagerDuty requirements

You need a PagerDuty REST API key. Both kinds work:

| Key | Where to create it in PagerDuty | Whose on-call shifts and assigned incidents you see |
| --- | --- | --- |
| Personal key (user token) | **My Profile** > **User Settings** > **Create API User Token**. Requires the advanced-permissions option, which is only available in **Business** and **Digital Operations** plans. | Yours. |
| Account-level key (general access) | **Integrations** > **Developer Tools** > **API Access Keys**. Requires the account owner or an admin. | The account owner's. |

If you can't create a personal key in your own PagerDuty account, use an account-level key. You are the owner there, so you see the same data.

## Installation

### Home Assistant Marketplace (recommended)

[![Open your Home Assistant instance and open a repository in the Marketplace.][marketplace-badge]][marketplace-link]

1. Use the button above, or go to **Settings** > **Marketplace** and search for **PagerDuty**.
2. Select **Install**, review the version, and select **Install** again.
3. The setup page of the integration opens when the installation is complete. If you close it, add the integration later as described under [Configuration](#configuration).

On Home Assistant versions before 2026.11, install the integration the same way through [HACS](https://hacs.xyz) and restart Home Assistant afterwards. The button above works there too.

### Manual installation

1. Open the directory (folder) for your HA configuration (where `configuration.yaml` is located).
2. Create a `custom_components` directory if it doesn't already exist.
3. Download the `custom_components/pagerduty/` directory of the [latest release][releases] and place it inside `custom_components`.
4. Restart Home Assistant.

## Configuration

Go to **Settings** > **Devices & services**, select **Add integration** and search for **PagerDuty**.

| Field | Description |
| --- | --- |
| API key | A [personal or account-level](#pagerduty-requirements) PagerDuty REST API key. |
| Ignored team IDs | Optional. Comma-separated IDs of teams whose services you don't want in Home Assistant, for example `PABC123,PDEF456`. The ID is the last part of the URL of the team's page in PagerDuty. |
| PagerDuty API server | `US` or `EU`, depending on the service region of your PagerDuty account. EU accounts have an address ending in `eu.pagerduty.com`. |

### More than one account

You can add as many PagerDuty accounts as you want. For each one, select **Add integration** again and enter the key of that account. This works for separate PagerDuty accounts, such as a company and a personal one, and for several people in the same PagerDuty account.

Each entry is named after its user and account, for example `Alex Smith (acme)`, and has its own sensors and calendars. They belong to a device called `PagerDuty_<user ID>`. Rename the device in Home Assistant to tell your accounts apart more easily.

A PagerDuty user can only be added once. To change the API key of a user, delete the entry and add it again. Home Assistant keeps the entity IDs.

## Entities

Data is refreshed every 30 seconds.

| Entity | Description |
| --- | --- |
| `PagerDuty Total Incidents` | Number of triggered and acknowledged incidents on your services. Attributes split the count by urgency and status. |
| `PagerDuty Assigned Incidents` | Number of incidents assigned to you. The `assigned_incidents` attribute lists the service, title, description, status and urgency of each. |
| `PD-<team>-<service>` | One sensor per service of your teams, with the number of triggered and acknowledged incidents. Attributes split the count by urgency and status. |
| `PagerDuty On-Call Schedule` | Calendar with all your on-call shifts for the next 14 days. |
| `PagerDuty <schedule>` | One calendar for each schedule you have shifts on, so automations can react to a single schedule. These calendars are disabled by default, enable the ones you need. |

The calendars only show shifts from PagerDuty schedules. If an escalation policy notifies you directly, without a schedule, you are always on call and the calendars stay empty.

Services that are added in PagerDuty later show up after you reload the integration.

## Use of notifications

The `notify.pagerduty` action triggers an incident on a service. You can get the service ID from the URL of the service's page in PagerDuty. If you have added several accounts, the integration uses the one that the service belongs to.

The integration uses the Events API v2 integration of the service, and creates one named "Home Assistant Integration" if the service has none, so there is no need to fiddle with integration keys. Creating it needs an API key that is not read-only.

The action does not work with the **Default Mobilization service** that PagerDuty adds to every account, because that service does not accept integrations. If you have no other service, create one in PagerDuty under **Services** > **Service Directory** > **New Service**.

```yaml
action: notify.pagerduty
data:
    message: "Your message here"
    data:
        service_id: "specific_service_id"
```

## Troubleshooting

To get debug logs, add this to `configuration.yaml` and restart Home Assistant:

```yaml
logger:
    logs:
        custom_components.pagerduty: debug
```

Debug logs contain details of your PagerDuty account, including integration keys. Review them before you share them.

## Removing the integration

Go to **Settings** > **Devices & services**, select **PagerDuty**, open the three dots menu of the entry and select **Delete**. Then uninstall it from the Marketplace, or delete the `custom_components/pagerduty` directory, and restart Home Assistant.

## Contributions

Contributions to the project are welcome! Please report problems in the [issue tracker][issues].

---

[issues]: https://github.com/jdrozdnovak/ha_pagerduty/issues
[license-shield]: https://img.shields.io/github/license/jdrozdnovak/ha_pagerduty.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-%40jdrozdnovak-blue.svg?style=for-the-badge
[marketplace-badge]: https://my.home-assistant.io/badges/marketplace_repository.svg
[marketplace-link]: https://my.home-assistant.io/redirect/hacs_repository/?owner=jdrozdnovak&repository=ha_pagerduty&category=integration
[releases-shield]: https://img.shields.io/github/release/jdrozdnovak/ha_pagerduty.svg?style=for-the-badge
[releases]: https://github.com/jdrozdnovak/ha_pagerduty/releases
[user_profile]: https://github.com/jdrozdnovak
