"""Install only the three pinned model directions needed by the configured RSS feeds."""
import socket
import sys

from offline_translate import MODEL_VERSIONS, translate_title


def main():
    # Downloads have a finite socket timeout; the workflow also bounds this step.
    socket.setdefaulttimeout(60)
    import argostranslate.package as package

    installed = {(p.from_code, p.to_code, p.package_version)
                 for p in package.get_installed_packages()}
    missing = [(pair, version) for pair, version in MODEL_VERSIONS.items()
               if (*pair, version) not in installed]
    if missing:
        package.update_package_index()
        available = {(p.from_code, p.to_code, p.package_version): p
                     for p in package.get_available_packages()}
        for pair, version in missing:
            model = available.get((*pair, version))
            if model is None:
                raise RuntimeError(f"Required translation model is unavailable: {pair} {version}")
            print(f"Installing offline model {pair[0]} -> {pair[1]} {version}", flush=True)
            downloaded = model.download()
            package.install_from_path(downloaded)
            downloaded.unlink(missing_ok=True)
    samples = {"en": "Scientists discover a new planet",
               "ja": "科学者が新しい惑星を発見しました",
               "de": "Wissenschaftler entdecken einen neuen Planeten"}
    for lang, title in samples.items():
        result = translate_title(title, lang)
        if not result:
            raise RuntimeError(f"Offline translation smoke test failed for {lang}")
        print(f"Ready ({lang} -> zh): {result}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Offline translation setup failed: {exc}", file=sys.stderr)
        sys.exit(1)
