cask "tasque" do
  version "1.0.3"
  sha256 "f7c9bf48b0a763352913a171f52533316c31ae8aa78754a4a83321fff1d4b335"

  url "https://tasque.club/downloads/Tasque-#{version}-mac-arm64.dmg"
  name "Tasque"
  desc "Task switcher that restores your apps, folders and tabs"
  homepage "https://tasque.club/"

  livecheck do
    url "https://tasque.club/downloads/latest.json"
    strategy :json do |json|
      json["version"]
    end
  end

  auto_updates true
  depends_on arch: :arm64
  depends_on macos: ">= :monterey"

  app "Tasque.app"

  uninstall quit: "com.tasque.desktop"

  zap trash: [
    "~/Library/Application Support/com.tasque.desktop",
    "~/Library/Caches/com.tasque.desktop",
    "~/Library/LaunchAgents/com.tasque.desktop.plist",
    "~/Library/Preferences/com.tasque.desktop.plist",
    "~/Library/Saved Application State/com.tasque.desktop.savedState",
    "~/Library/WebKit/com.tasque.desktop",
  ]
end
