"""Initialize the private revision store explicitly from the legacy JSON configuration."""

import argparse
import sqlite3

from app.api_config import load_api_settings
from app.services.commercial_config import get_commercial_config
from app.services.configuration_models import Configuration, MAX_PROFILE_BYTES
from app.services.configuration_store import ConfigurationStore, configuration_directory
from app.services.printing_config import load_printing_config
from app.services.slicer import ORCA_PRINTER_PROFILES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["bootstrap", "initialize-profiles"])
    args = parser.parse_args()
    if args.command == "initialize-profiles":
        from app.services.managed_profiles import initialize_profiles

        try:
            store = ConfigurationStore(configuration_directory(), production=load_api_settings().environment == "production")
            result = initialize_profiles(store)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            parser.exit(1, "Profile initialization failed. Check the original approved profile files, pinned engine and private revision store.\n")
        print(f"Profile management initialized. Historical revisions without all original profiles: {result['revisions_unavailable']}.")
        return
    try:
        catalogue = load_printing_config()
        config = Configuration.model_validate({
            "schema_version": 1, "pricing": get_commercial_config(), "catalogue": catalogue,
            "machine_order": list(catalogue["machines"]),
            "integrations": {"schema_version": 1}, "analytics": {"schema_version": 1}, "storage": {"schema_version": 1},
        })
        store = ConfigurationStore(configuration_directory(), production=load_api_settings().environment == "production")
        hashes, bundle = store.verify(config)
        for key, machine in config.catalogue.machines.items():
            if machine.quoting_enabled and machine.profile_ready:
                with ORCA_PRINTER_PROFILES[key].open("rb") as stream:
                    if stream.read(MAX_PROFILE_BYTES + 1) != bundle[f"printers/{machine.machine_profile}"]:
                        raise ValueError("The previous effective printer profile differs from its approved copy.")
        revision = store.bootstrap(config, hashes=hashes)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        parser.exit(1, "Bootstrap failed. Check the existing JSON configuration, effective profiles and private storage.\n")
    print(f"Configuration initialized at revision {revision.id}.")


if __name__ == "__main__":
    main()
