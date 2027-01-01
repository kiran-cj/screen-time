-- Default categories. Applied on first run and again whenever storage's SEED_VERSION is
-- bumped after adding apps here (INSERT OR IGNORE keeps user edits).
-- Categories are joined to spans at report time, so editing a row here or in the
-- database re-categorises all past history.

INSERT OR IGNORE INTO categories (exe, display_name, category) VALUES
    -- Browsers
    ('chrome.exe',              'Google Chrome',        'Browsing'),
    ('msedge.exe',              'Microsoft Edge',       'Browsing'),
    ('firefox.exe',             'Firefox',              'Browsing'),
    ('brave.exe',               'Brave',                'Browsing'),
    ('opera.exe',               'Opera',                'Browsing'),
    -- Development
    ('code.exe',                'Visual Studio Code',   'Development'),
    ('devenv.exe',              'Visual Studio',        'Development'),
    ('pycharm64.exe',           'PyCharm',              'Development'),
    ('idea64.exe',              'IntelliJ IDEA',        'Development'),
    ('windowsterminal.exe',     'Windows Terminal',     'Development'),
    ('cmd.exe',                 'Command Prompt',       'Development'),
    ('powershell.exe',          'PowerShell',           'Development'),
    ('pwsh.exe',                'PowerShell',           'Development'),
    ('githubdesktop.exe',       'GitHub Desktop',       'Development'),
    -- Productivity
    ('winword.exe',             'Microsoft Word',       'Productivity'),
    ('excel.exe',               'Microsoft Excel',      'Productivity'),
    ('powerpnt.exe',            'Microsoft PowerPoint', 'Productivity'),
    ('onenote.exe',             'OneNote',              'Productivity'),
    ('outlook.exe',             'Outlook',              'Productivity'),
    ('olk.exe',                 'Outlook',              'Productivity'),
    ('notepad.exe',             'Notepad',              'Productivity'),
    ('acrobat.exe',             'Adobe Acrobat',        'Productivity'),
    ('notion.exe',              'Notion',               'Productivity'),
    ('obsidian.exe',            'Obsidian',             'Productivity'),
    ('claude.exe',              'Claude',               'Productivity'),
    ('chatgpt.exe',             'ChatGPT',              'Productivity'),
    -- Social and communication
    ('teams.exe',               'Microsoft Teams',      'Social'),
    ('ms-teams.exe',            'Microsoft Teams',      'Social'),
    ('slack.exe',               'Slack',                'Social'),
    ('discord.exe',             'Discord',              'Social'),
    ('whatsapp.exe',            'WhatsApp',             'Social'),
    ('whatsapp.root.exe',       'WhatsApp',             'Social'),
    ('telegram.exe',            'Telegram',             'Social'),
    ('zoom.exe',                'Zoom',                 'Social'),
    -- Entertainment
    ('spotify.exe',             'Spotify',              'Entertainment'),
    ('vlc.exe',                 'VLC',                  'Entertainment'),
    ('netflix.exe',             'Netflix',              'Entertainment'),
    ('steam.exe',               'Steam',                'Entertainment'),
    -- System
    ('explorer.exe',            'Desktop',              'System'),
    ('systemsettings.exe',      'Settings',             'System'),
    ('taskmgr.exe',             'Task Manager',         'System'),
    ('screentime.exe',          'Screen Time',          'System');

-- Colours and default order for the window. Colours must be unique (upper-case hex).
INSERT OR IGNORE INTO category_defs (name, color, sort, is_other) VALUES
    ('Development',   '#5B9CF0', 1, 0),
    ('Browsing',      '#E3A23F', 2, 0),
    ('Productivity',  '#5FBF74', 3, 0),
    ('Social',        '#A785DD', 4, 0),
    ('Entertainment', '#DE6A7C', 5, 0),
    ('System',        '#8FA3B8', 6, 0),
    ('Other',         '#8A8A8A', 7, 1);
